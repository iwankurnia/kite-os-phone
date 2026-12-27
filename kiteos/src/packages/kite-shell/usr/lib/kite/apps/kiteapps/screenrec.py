"""Screen recording for Screenshot's Video choice (no GTK): wf-recorder's
command line, the sound device, the VA-API device, file names, the life of
one recording with pauses, joining its pieces, and its two taskbar (tray)
buttons.

The recorder is Debian's wf-recorder 0.5 (wlr-screencopy). Battery first:

- H.264 on the graphics chip through VA-API (`-c h264_vaapi -d
  /dev/dri/renderD128`) whenever a render node with a VA driver for its
  kernel driver is there (Intel i915/xe: iHD or i965; AMD amdgpu:
  radeonsi). wf-recorder adds `scale_vaapi=format=nv12` itself. Software
  (libx264, preset veryfast, yuv420p so every player takes it) only when
  there is no such device, or when the VA-API run fails within the first
  seconds of the first piece (then once more in software, and software for
  the rest of the host's life).
- wf-recorder asks the compositor for a frame only when the screen changes
  (damage), so a still screen costs next to nothing. In Battery saver the
  frame rate is held to SAVER_FPS (`-r 30`); otherwise it follows the
  screen (up to its refresh rate).
- Nothing here polls: the app hears each process end through GLib's child
  watch, and the tray buttons are D-Bus objects that wait for a click.

Pausing: wf-recorder 0.5 cannot pause. A recording is therefore one or
more pieces, piece-001.ts, piece-002.ts ..., in a hidden folder beside the
video it becomes (".Screen recording <date>.parts" in ~/Videos/Screen
recordings: the same disk, not RAM). Pause ends the piece (SIGINT, which
makes wf-recorder finish its file); Resume starts the same command again
into the next piece; Stop ends the last one. Then the pieces become one MP4
without re-encoding, by GStreamer (tsdemux, splitmuxsrc, mp4mux):
join_now(), run off the main loop.

The pieces are MPEG transport streams, as television sends them: whatever is
there plays. An MP4 says at its very end where everything in it is, so one
that a power cut or a kill ends cannot be played; Matroska holds five seconds
back. They are written through a pipe (piped()), or nothing of the first
seconds would be there. The way into an MP4 reads and writes it once more, a second for 100 MB; without room
for that, one piece stays what it is. What was cut off is made a video when Screenshot is opened next (rescue()).

    recorder_command(path, geometry, va_device, audio, fps)   the argv
    guarded(argv)          the argv run under setpriv --pdeathsig INT, so
                           the piece is finished if the app host dies
    Session(spawn)         start / pause / resume / stop / ended / joined / abandon
    join_now(pieces, target, audio)    (ok, message); blocking
    TrayItem(kind, n, on_activate)     a StatusNotifierItem of its own
"""
import os
import shutil
import signal
import subprocess
import sys
import sysconfig
import time

from . import shots

RECORDER = "wf-recorder"
FOLDER = "Screen recordings"
WORD = "Screen recording"
EXT = ".mp4"

SOUND_NONE, SOUND_COMPUTER, SOUND_MIC = "none", "computer", "mic"
SOUNDS = ((SOUND_NONE, "None"), (SOUND_COMPUTER, "Computer sound"), (SOUND_MIC, "Microphone"))
DEFAULT_SOUND = SOUND_NONE

SAVER_FPS = 30                  # Battery saver: at most this many frames a second
SMALL = None                    # (width, frames a second) of a video where the processor is a phone's
X264_PRESET = "veryfast"        # software only: little CPU for a file still small enough
# wf-recorder's own way to yuv420p ("-x") keeps the full range and says nothing of
# it, so players showed every recording too bright (found 2026-12-26).
X264_COLOURS = "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"
FALLBACK_SECONDS = 5            # a VA-API run that fails sooner is tried again in software
STOP_TERM_SECONDS = 10          # after SIGINT: SIGTERM if it has not ended by then
STOP_KILL_SECONDS = 5           # then SIGKILL after this many more
PIECE_EXT = ".ts"
PIECE_GLOB = "piece-*" + PIECE_EXT
ROOM = 20 * 1000 * 1000         # bytes that stay free when the pieces become one
WHOLE_NAME, WHOLE_GLOB = "whole-%03d.mp4", "whole-*.mp4"      # the pieces of a video with pauses, on their way
JOINED = "joined.mp4"           # the join is written here first, then renamed into place

# kernel driver of the render node -> VA-API drivers that encode H.264 on it
VA_DRIVERS = {
    "i915": ("iHD", "i965"),
    "xe": ("iHD",),
    "amdgpu": ("radeonsi",),
}

IDLE, RECORDING, PAUSING, PAUSED, STOPPING, SAVING = \
    "idle", "recording", "pausing", "paused", "stopping", "saving"
RUNNING = (RECORDING, PAUSING, STOPPING)       # a wf-recorder process is there


# ---------------------------------------------------------------- places --
def videos_dir(env=None, home=None):
    """~/Videos/Screen recordings (the XDG videos folder when it is set)."""
    return os.path.join(shots.user_dir("VIDEOS", "Videos", env, home), FOLDER)


def unique_name(folder, now=None):
    """'Screen recording 2026-12-09 10-30-00.mp4', named as screenshots are."""
    return shots.unique_name(folder, now, word=WORD, ext=EXT)


def parts_dir(target):
    """The hidden folder the pieces of TARGET are recorded into, beside it."""
    folder, name = os.path.split(target)
    return os.path.join(folder, ".%s.parts" % os.path.splitext(name)[0])


def kept_dir(target):
    """Where pieces are left, visible, when they could not become TARGET."""
    folder, name = os.path.split(target)
    return os.path.join(folder, "%s (pieces)" % os.path.splitext(name)[0])


def piece_name(parts, n):
    """piece-001.ts ...: the names sort in recording order (the join reads
    them so)."""
    return os.path.join(parts, "piece-%03d%s" % (n, PIECE_EXT))


def piece_plays(path):
    """Is there anything in PATH to be played? Packets of 188 bytes, each with
    its mark; an MP4 (the pieces of before) only when it is whole. OSError when
    it cannot be read just now: "no" is a reason to throw it away."""
    try:
        with open(path, "rb") as f:
            head = f.read(188 * 20)
    except FileNotFoundError:
        return False
    if not path.endswith(PIECE_EXT):
        return mp4_complete(path)
    return len(head) == 188 * 20 and set(head[::188]) == {0x47}


def piece_sounds(path):
    """Has a piece sound? Its table of what is in it names AAC (0F, a number of 13 bits, no descriptions)."""
    import re
    try:
        with open(path, "rb") as f:
            head = f.read(188 * 20)
    except OSError:
        return False
    return any(re.search(rb"\x02[\xb0-\xbf].{10,60}\x0f[\xe0-\xff].\xf0", head[n:n + 188], re.DOTALL) for n in range(0, len(head), 188))


def mp4_complete(path):
    """Is PATH a finished MP4 (its top-level boxes include moov)? A piece
    cut off (wf-recorder killed) or empty has none and cannot be played."""
    try:
        with open(path, "rb") as f:
            end = os.fstat(f.fileno()).st_size
            pos = 0
            while pos + 8 <= end:
                f.seek(pos)
                head = f.read(16)
                size = int.from_bytes(head[:4], "big")
                kind = head[4:8]
                if size == 1 and len(head) >= 16:
                    size = int.from_bytes(head[8:16], "big")
                elif size == 0:
                    size = end - pos
                if kind == b"moov":
                    return True
                if size < 8:
                    return False
                pos += size
    except OSError:
        pass
    return False


def tools_missing(mode, which=None):
    """The programs a recording in MODE needs that are not installed."""
    which = which or shutil.which
    need = [RECORDER] + (["slurp"] if mode in ("area", "window") else [])
    return [t for t in need if which(t) is None]


def missing_text(missing, video):
    """The banner over the button when programs are missing, or ""."""
    if not missing:
        return ""
    return "%s %s, which %s not installed." % ("Screen recording needs" if video else "Screenshots need",
                                               " and ".join(missing), "is" if len(missing) == 1 else "are")


# ------------------------------------------------------------- the chip --
def va_driver_dirs(env=None):
    env = os.environ if env is None else env
    if env.get("LIBVA_DRIVERS_PATH"):
        return [d for d in env["LIBVA_DRIVERS_PATH"].split(":") if d]
    arch = sysconfig.get_config_var("MULTIARCH") or "x86_64-linux-gnu"
    return ["/usr/lib/%s/dri" % arch, "/usr/lib/dri"]


def va_device(dev="/dev/dri", sys_drm="/sys/class/drm", driver_dirs=None, access=os.access, env=None):
    """The first render node (/dev/dri/renderD128 ...) this user may open
    whose kernel driver has a VA-API driver installed that encodes H.264,
    or None (then the recording is encoded in software)."""
    dirs = va_driver_dirs(env) if driver_dirs is None else driver_dirs
    try:
        nodes = sorted(n for n in os.listdir(dev) if n.startswith("renderD"))
    except OSError:
        return None
    for node in nodes:
        path = os.path.join(dev, node)
        if not access(path, os.R_OK | os.W_OK):
            continue
        try:
            kernel = os.path.basename(os.readlink(os.path.join(sys_drm, node, "device", "driver")))
        except OSError:
            continue
        for name in VA_DRIVERS.get(kernel, ()):
            if any(os.path.exists(os.path.join(d, "%s_drv_video.so" % name)) for d in dirs):
                return path
    return None


def power_mode(path=None):
    """saving, balanced, ac or full (kite-power writes /run/kite/power);
    "" when it cannot be read. Read once when a recording starts."""
    try:
        with open(path or os.environ.get("KITE_POWER_FILE", "/run/kite/power"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def frame_rate(power_mode):
    """`-r` for the power mode (/run/kite/power): SAVER_FPS in Battery saver,
    else None (the screen's own rate, frames only when something changes)."""
    return SAVER_FPS if power_mode == "saving" else None


# ---------------------------------------------------------------- sound --
class SoundError(Exception):
    pass


def sound_device(choice, run=subprocess.run):
    """The PulseAudio name of the device to record, or None for no sound:
    the default output's monitor (what the computer plays) or the default
    input (the microphone). SoundError when it cannot be found."""
    if choice in (None, SOUND_NONE):
        return None
    what = "get-default-sink" if choice == SOUND_COMPUTER else "get-default-source"
    try:
        p = run(["pactl", what], capture_output=True, text=True, timeout=3)
        name = p.stdout.strip() if p.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        name = ""
    if not name:
        raise SoundError("The computer's sound output could not be found." if choice == SOUND_COMPUTER
                         else "No microphone could be found.")
    return name + ".monitor" if choice == SOUND_COMPUTER and not name.endswith(".monitor") else name


# -------------------------------------------------------- the command --
def recorder_command(out_path, geometry=None, va_device=None, audio=None, fps=None):
    """wf-recorder's argv. GEOMETRY (x, y, w, h) in layout pixels, as slurp
    gives it; VA_DEVICE a render node for hardware H.264, else software;
    AUDIO a PulseAudio device name; FPS a constant frame rate."""
    cmd = [RECORDER]
    if geometry:
        cmd += ["-g", "%d,%d %dx%d" % tuple(geometry)]
    if va_device:
        cmd += ["-c", "h264_vaapi", "-d", va_device]
    else:
        cmd += ["-c", "libx264", "-p", "preset=" + ("ultrafast" if SMALL else X264_PRESET),
                "-F", X264_COLOURS.replace("scale=", "scale=%d:-2:" % SMALL[0], 1) if SMALL else X264_COLOURS]
        cmd += [w for name in ("colorspace=bt709", "color_primaries=bt709", "color_trc=bt709", "color_range=tv") for w in ("-p", name)]
        if SMALL:
            fps = min(fps or SMALL[1], SMALL[1])
    if fps:
        cmd += ["-r", str(int(fps))]
    if audio:
        # pactl's names are PulseAudio's (PipeWire answers as pipewire-pulse)
        cmd += ["--audio-backend=pulse", "--audio=" + audio]
    return cmd + ["-f", out_path]


PIPED = ('pipe=${XDG_RUNTIME_DIR:-/tmp}/kite-recording.$$; mkfifo -m 600 "$pipe" || exit 1; cat "$pipe" > "$1" & shift; exec 3> "$pipe"; rm "$pipe"; exec "$@"')


def piped(argv):
    """ARGV ("... -f PIECE") so that every picture is in PIECE at once. FFmpeg
    collects 256 KB before it writes into a file, a quarter of a minute of a
    screen that hardly changes (measured, 2026-12-27); into a pipe it writes
    each picture. `cat` has the other end, and ends with it; the process that
    is started becomes wf-recorder itself, so signals reach it. (The pipe is not
    beside the video: a memory card's file system may have none.)"""
    return ["sh", "-c", PIPED, "sh", argv[-1], *argv[:-2], "-m", "mpegts", "-f", "pipe:3"]


def settled(path, seconds=2.0):
    """wf-recorder has ended: wait until the last of it is in PATH (a few ms)."""
    end = time.monotonic() + seconds
    while in_use([os.path.realpath(path)]) and time.monotonic() < end:
        time.sleep(0.005)


def guarded(argv, which=None):
    """ARGV under setpriv --pdeathsig INT (util-linux): should the process
    that started it end, wf-recorder hears SIGINT and finishes its file.
    Start it from the main thread (the signal follows the starting thread)."""
    setpriv = (which or shutil.which)("setpriv")
    return [setpriv, "--pdeathsig", "INT", "--"] + list(argv) if setpriv else list(argv)


def clock_text(seconds):
    """0:07, 12:34, 1:02:03."""
    s = max(0, int(seconds))
    h, m, s = s // 3600, s // 60 % 60, s % 60
    return "%d:%02d:%02d" % (h, m, s) if h else "%d:%02d" % (m, s)


def error_text(log, status=None, lines=4):
    """What to tell the person when wf-recorder failed: the last lines it
    wrote, else its exit status."""
    kept = [ln.strip() for ln in (log or "").splitlines() if ln.strip()]
    if kept:
        return "\n".join(kept[-lines:])
    if status is None:
        return "wf-recorder stopped unexpectedly."
    return "wf-recorder stopped with exit status %s." % status


# ---------------------------------------------------- one recording --
class Outcome:
    def __init__(self, kind, path=None, message="", seconds=0.0, pieces=()):
        # "paused", "resumed", "retry" (again in software), "join" (pieces
        # to join into PATH), "saved", "failed"
        self.kind = kind
        self.path = path
        self.message = message
        self.seconds = seconds
        self.pieces = list(pieces)

    def __repr__(self):
        return "Outcome(%r, %r, %r)" % (self.kind, self.path, self.message)


class Session:
    """The state of the app's one recording.

    SPAWN(argv) starts a process and returns an object with
    send_signal(signum) (a Gio.Subprocess, or a fake in the tests).
    start() takes MAKE_ARGV(piece_path, hardware): the same command for
    every piece. The app calls ended() when the process has ended and
    joined() when the pieces are joined.

        idle -> recording -> pausing -> paused -> recording ...
                          -> stopping -> saving -> idle
    """

    def __init__(self, spawn, clock=time.monotonic):
        self.spawn = spawn
        self.clock = clock
        self.state = IDLE
        self.proc = None
        self.target = None          # the video it becomes
        self.parts = None           # its hidden folder of pieces
        self.pieces = []            # finished pieces, in order
        self.piece = None           # the piece being recorded
        self.make_argv = None
        self.hardware = False
        self.started = 0.0          # when the current piece started
        self.done = 0.0             # seconds recorded in the pieces before it
        self.error = ""             # why it ended by itself
        self.resume_wanted = False  # Resume while the pause was still finishing
        self.va_broken = False      # a VA-API run failed at once: software from now on
        self.retrying = False       # this recording is that software retry

    @property
    def active(self):
        return self.state != IDLE

    @property
    def paused(self):
        return self.state in (PAUSING, PAUSED)

    def start(self, target, make_argv, hardware):
        if self.active:
            raise RuntimeError("already recording")
        parts = parts_dir(target)
        os.makedirs(parts, exist_ok=True)
        self.target, self.parts, self.make_argv = target, parts, make_argv
        self.hardware = bool(hardware)
        self.pieces, self.done, self.error = [], 0.0, ""
        self.resume_wanted = self.retrying = False
        try:
            return self._next_piece()
        except Exception:
            self._drop_parts()
            self.state = IDLE
            raise

    def _next_piece(self):
        path = piece_name(self.parts, len(self.pieces) + 1)
        self.proc = self.spawn(self.make_argv(path, self.hardware))
        self.piece = path
        self.started = self.clock()
        self.state = RECORDING
        return self.proc

    def elapsed(self):
        """Seconds recorded, pauses left out."""
        if self.state == RECORDING:
            return self.done + self.clock() - self.started
        return self.done

    def _freeze(self):
        if self.state == RECORDING:
            self.done += self.clock() - self.started

    def _signal(self, signum):
        try:
            self.proc.send_signal(signum)
        except (OSError, AttributeError):
            pass

    def pause(self):
        """End the current piece (SIGINT). False when not recording."""
        if self.state != RECORDING:
            return False
        self._freeze()
        self.state = PAUSING
        self.resume_wanted = False
        self._signal(signal.SIGINT)
        return True

    def resume(self):
        """Start the next piece; while the pause is still finishing, as soon
        as it has. False when not paused. Raises what spawning raised."""
        if self.state == PAUSING:
            self.resume_wanted = True
            return True
        if self.state != PAUSED:
            return False
        self._next_piece()
        return True

    def stop(self):
        """Recording or pausing: SIGINT, then ended() finishes (None).
        Paused: finished at once (the Outcome)."""
        if self.state == RECORDING:
            self._freeze()
            self.state = STOPPING
            self._signal(signal.SIGINT)
        elif self.state == PAUSING:
            self.state = STOPPING
            self.resume_wanted = False
        elif self.state == PAUSED:
            return self._finish()
        return None

    def ended(self, status, log="", exists=os.path.exists, size=os.path.getsize):
        """The current process ended with STATUS (exit code; None when a
        signal ended it). The Outcome: paused, resumed, retry, join or
        failed; None when no process was running."""
        if self.state not in RUNNING:
            return None
        path, state = self.piece, self.state
        ran = self.clock() - self.started
        self.proc, self.piece = None, None
        try:
            written = exists(path) and size(path) > 0
            written = written and piece_plays(path)
        except TypeError:
            written = False
        except OSError:                           # there, and not to be read now: kept, the join says what is wrong
            pass
        if written:
            self.pieces.append(path)
        else:
            self._remove(path)                    # nothing, or a file no player can open
        if state == PAUSING:
            self.state = PAUSED
            if self.resume_wanted:
                self.resume_wanted = False
                try:
                    self._next_piece()
                except Exception as e:            # noqa: BLE001 - the app says it; still paused
                    return Outcome("paused", message=str(e), seconds=self.done)
                return Outcome("resumed", seconds=self.done)
            return Outcome("paused", seconds=self.done)
        if state == STOPPING:
            return self._finish()
        # it ended by itself
        self._freeze()
        self.state = STOPPING
        failed = status not in (0, None)
        if (failed and self.hardware and not self.pieces
                and path == piece_name(self.parts, 1) and ran < FALLBACK_SECONDS):
            # the chip's encoder did not take the first piece: once more in software
            self.va_broken = self.retrying = True
            self.hardware = False
            self.done = 0.0
            try:
                self._next_piece()
            except Exception as e:                # noqa: BLE001
                self.error = str(e)
                return self._finish()
            return Outcome("retry", message=error_text(log, status))
        if failed or status is None:
            self.error = error_text(log, status)
            if self.retrying:
                # software failed as well: the chip was not the trouble (sound,
                # the screen), so the next recording tries the chip again
                self.va_broken = False
        return self._finish()

    def _finish(self):
        seconds = self.done
        if self.pieces:
            self.state = SAVING
            return Outcome("join", self.target, self.error, seconds, self.pieces)
        self._drop_parts()
        self.state = IDLE
        return Outcome("failed", None, self.error or "No video was written.", seconds)

    def joined(self, ok, message="", target=None):
        """The join is over. Saved (TARGET: under another name than was
        planned): the pieces go. Failed: they are kept, in a visible folder,
        and the message says where."""
        target, seconds, note = target or self.target, self.done, self.error
        self.state = IDLE
        self.pieces = []
        if ok:
            shutil.rmtree(self.parts, ignore_errors=True)
            return Outcome("saved", target, note, seconds)
        self._remove(os.path.join(self.parts, JOINED))
        kept = self._keep()
        where = (" The pieces are in %s." % kept) if kept else ""
        return Outcome("failed", None, "The pieces could not be joined: %s.%s" % (message or "unknown error", where),
                       seconds)

    def abandon(self):
        """The app is going away (its window destroyed, the host ending).
        A running wf-recorder gets SIGINT and finishes its piece on its own.
        Nothing is joined now; what is there is left where it can be found:
        the only piece under the video's own name (a file being written can
        be renamed), several pieces in a visible "... (pieces)" folder.
        Returns where it went (or None)."""
        if not self.active:
            return None
        state = self.state
        if state in RUNNING:
            self._signal(signal.SIGINT)
        current = [self.piece] if state in RUNNING and self.piece else []
        files = self.pieces + current
        self.state, self.proc = IDLE, None
        where = None
        if len(files) == 1 and state != SAVING:
            try:
                where = plain_name(self.target, files[0])
                os.replace(files[0], where)
            except OSError:
                where = self._keep()
            else:
                self._drop_parts()
        elif files or state == SAVING:
            where = self._keep()
        else:
            self._drop_parts()
        return where

    # ---- files ----
    @staticmethod
    def _remove(path):
        try:
            if path:
                os.unlink(path)
        except OSError:
            pass

    def _drop_parts(self):
        try:
            if self.parts:
                os.rmdir(self.parts)              # only when empty: never a piece
        except OSError:
            pass

    def _keep(self):
        """Make the hidden folder visible; its new path, or None."""
        if not self.parts or not os.path.isdir(self.parts):
            return None
        try:
            if not os.listdir(self.parts):
                os.rmdir(self.parts)              # nothing in it to keep
                return None
        except OSError:
            pass
        kept = kept_dir(self.target)
        n = 2
        while os.path.exists(kept):
            kept = "%s (%d)" % (kept_dir(self.target), n)
            n += 1
        try:
            os.rename(self.parts, kept)
        except OSError:
            return self.parts
        return kept


def in_use(paths, proc="/proc"):
    """Does a program of this person have one of PATHS open?"""
    paths = set(paths)
    for pid in os.listdir(proc):
        if not pid.isdecimal():
            continue
        folder = os.path.join(proc, pid, "fd")
        try:
            for fd in os.listdir(folder):
                if os.readlink(os.path.join(folder, fd)) in paths:
                    return True
        except OSError:
            continue                    # somebody else's, or it has just ended
    return False


def rescue(folder):
    """Recordings whose app was ended in the middle (no memory left, a crash):
    wf-recorder finished its piece by itself, but in a hidden folder that
    nobody looks into; or the power went, and the last piece ends in the
    middle. They become the video as at Stop, or, where that does not work, a
    folder that can be seen; what no player can open goes, as when a recording
    ends (ended()). One that still runs is left alone. Returns what was found
    again. Blocking."""
    out = []
    try:
        folder = os.path.realpath(folder)       # as /proc names what is open
        listed = sorted(os.listdir(folder))
    except OSError:
        return out
    for name in listed:
        parts = os.path.join(folder, name)
        if not (name.startswith("." + WORD) and name.endswith(".parts")) or not os.path.isdir(parts):
            continue
        target = os.path.join(folder, name[1:-len(".parts")] + EXT)
        try:
            pieces = [os.path.join(parts, p) for p in sorted(os.listdir(parts))]
            newest = max(os.stat(p).st_mtime for p in [parts] + pieces)
            if time.time() - newest < 60 or in_use(pieces):
                continue
            for path in list(pieces):
                if not os.path.basename(path).startswith("piece-") or not piece_plays(path):
                    os.unlink(path)
                    pieces.remove(path)
            if not pieces:
                os.rmdir(parts)
            elif not os.path.exists(target) and (made := join_now(pieces, target, any(map(piece_sounds, pieces))))[0]:
                shutil.rmtree(parts, ignore_errors=True)
                out.append(made[2])
            elif not os.path.exists(kept_dir(target)):
                os.rename(parts, kept_dir(target))
                out.append(kept_dir(target))
        except OSError:
            continue                    # next time
    return out


# ------------------------------------------------------------- joining --
def gst_quote(text):
    """TEXT as a quoted value in a gst-launch description."""
    return '"%s"' % text.replace("\\", "\\\\").replace('"', '\\"')


def whole_description(piece, out_path, audio):
    """The GStreamer pipeline that makes a PIECE an MP4, copying the H.264
    (and AAC) as they are: no decoding, no encoding."""
    desc = ("filesrc location=%s ! tsdemux name=src mp4mux name=mux ! filesink location=%s "
            "src. ! queue ! h264parse ! mux.video_0" % (gst_quote(piece), gst_quote(out_path)))
    return desc + (" src. ! queue ! aacparse ! mux.audio_0" if audio else "")


def join_description(parts, out_path, audio):
    """And the one that joins PARTS/whole-*.mp4 into OUT_PATH, picture and
    sound beginning together again in each."""
    desc = ("splitmuxsrc name=src location=%s mp4mux name=mux ! filesink location=%s "
            "src.video_0 ! queue ! h264parse ! mux.video_0"
            % (gst_quote(os.path.join(parts, WHOLE_GLOB)), gst_quote(out_path)))
    if audio:
        desc += " src.audio_0 ! queue ! aacparse ! mux.audio_0"
    return desc


def join_timeout(pieces):
    """Seconds the join may take: a minute, and a second more for every
    10 MB (it only copies; the eMMC reads far faster)."""
    total = 0
    for p in pieces:
        try:
            total += os.path.getsize(p)
        except OSError:
            pass
    return 60 + total // 10_000_000


def plain_name(target, piece):
    """What a single PIECE is called when it stays as it was recorded."""
    return os.path.splitext(target)[0] + os.path.splitext(piece)[1]


def join_now(pieces, target, audio):
    """Make TARGET from PIECES (all in one folder, named by piece_name):
    GStreamer writes JOINED beside them, and when that is on the disk it gets
    its name. (ok, message, path): a single piece that cannot be made an MP4,
    for want of room most likely, is the video as it is. Blocking: run it off
    the main loop."""
    if not pieces:
        return False, "there is nothing to join", None
    parts, many = os.path.dirname(pieces[0]), len(pieces) > 1
    out, ok, message = os.path.join(parts, JOINED), False, ""
    if all(p.endswith(PIECE_EXT) for p in pieces):
        try:
            sizes = sum(os.path.getsize(p) for p in pieces)
            room = shutil.disk_usage(parts).free - sizes * (2 if many else 1) - ROOM
        except OSError as e:
            return False, e.strerror or str(e), None
        audio, wholes = audio and all(map(piece_sounds, pieces)), []
        try:
            if room <= 0:
                message = "there is not enough room to make one video of them"
            elif not many:
                ok, message = _run(whole_description(pieces[0], out, audio), out, join_timeout(pieces))
            else:
                for n, piece in enumerate(pieces, 1):
                    wholes.append(os.path.join(parts, WHOLE_NAME % n))
                    ok, message = _run(whole_description(piece, wholes[-1], audio), wholes[-1], join_timeout([piece]))
                    if not ok:
                        break
                else:
                    ok, message = _run(join_description(parts, out, audio), out, join_timeout(pieces))
            if ok:
                with open(out, "rb") as f:      # the pieces go afterwards
                    os.fsync(f.fileno())
                os.replace(out, target)
        except OSError as e:
            ok, message = False, e.strerror or str(e)
        finally:
            for path in [*wholes, out]:
                if os.path.exists(path):
                    os.unlink(path)
    elif many:
        message = "they are of another kind"
    if ok or many:
        return ok, message, target if ok else None
    try:
        name = plain_name(target, pieces[0])
        os.replace(pieces[0], name)
    except OSError as e:
        return False, e.strerror or str(e), None
    return True, "", name


def _run(description, out, timeout):
    """(ok, message): the pipeline DESCRIPTION has written OUT."""
    try:
        import gi
        gi.require_version("Gst", "1.0")
        from gi.repository import Gst
        Gst.init(None)
        pipeline = Gst.parse_launch(description)
    except (ImportError, ValueError) as e:
        return False, "GStreamer is not available (%s)" % e
    except Exception as e:                        # noqa: BLE001 - GLib.Error: an element is missing
        return False, getattr(e, "message", None) or str(e)
    try:
        pipeline.set_state(Gst.State.PLAYING)
        msg = pipeline.get_bus().timed_pop_filtered(timeout * Gst.SECOND,
                                                    Gst.MessageType.EOS | Gst.MessageType.ERROR)
    finally:
        pipeline.set_state(Gst.State.NULL)
    if msg is None:
        return False, "joining took too long"
    if msg.type == Gst.MessageType.ERROR:
        err, _debug = msg.parse_error()
        return False, err.message
    if not mp4_complete(out):
        return False, "the joined video is empty"
    return True, ""


# ----------------------------------------------------- the tray buttons --
TRAY_WATCHER = "org.kde.StatusNotifierWatcher"
TRAY_WATCHER_PATH = "/StatusNotifierWatcher"
TRAY_ITEM = "org.kde.StatusNotifierItem"
TRAY_PATH = "/StatusNotifierItem"
TRAY_PAUSE, TRAY_STOP = "pause", "stop"
TRAY_XML = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconPixmap" type="a(iiay)" access="read"/>
    <property name="AttentionIconName" type="s" access="read"/>
    <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <signal name="NewIcon"/>
    <signal name="NewToolTip"/>
    <signal name="NewTitle"/>
    <signal name="NewStatus"><arg type="s"/></signal>
  </interface>
</node>
"""
TRAY_TYPES = {"Category": "s", "Id": "s", "Title": "s", "Status": "s", "IconName": "s", "IconPixmap": "a(iiay)",
              "AttentionIconName": "s", "ToolTip": "(sa(iiay)ss)", "ItemIsMenu": "b", "Menu": "o"}


def tray_name(pid, n):
    """The item's bus name, as the specification asks."""
    return "org.kde.StatusNotifierItem-%d-%d" % (pid, n)


def tray_look(kind, paused=False):
    """(icon name, tooltip) of the Pause/Resume or the Stop button."""
    if kind == TRAY_STOP:
        return "media-playback-stop-symbolic", "Stop recording"
    if paused:
        return "media-record-symbolic", "Resume recording"
    return "media-playback-pause-symbolic", "Pause recording"


def tray_properties(kind, paused=False):
    """The item's properties as plain values (TRAY_TYPES gives their D-Bus
    types). No menu: a click does the thing."""
    icon, tip = tray_look(kind, paused)
    return {"Category": "ApplicationStatus", "Id": "kite-screenshot-%s" % kind, "Title": "Screen recording",
            "Status": "Active", "IconName": icon, "IconPixmap": [], "AttentionIconName": "",
            "ToolTip": ("", [], tip, ""), "ItemIsMenu": False, "Menu": "/NO_DBUSMENU"}


def session_connection():
    """A connection of its own to the session bus: each item has its own
    name and its own /StatusNotifierItem; closing it (or the process
    ending, or crashing) takes the item off the taskbar."""
    from gi.repository import Gio
    address = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SESSION, None)
    return Gio.DBusConnection.new_for_address_sync(
        address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
        None, None)


class TrayItem:
    """One button on the taskbar's tray (StatusNotifierItem) while a
    recording runs: Pause/Resume or Stop. A left click (Activate) calls
    ON_ACTIVATE on the main loop. Costs nothing while it waits: an object
    on a socket; the icon changes only on pause and resume."""

    def __init__(self, kind, n, on_activate, connect=None, pid=None):
        self.kind = kind
        self.name = tray_name(os.getpid() if pid is None else pid, n)
        self.on_activate = on_activate
        self.connect = connect or session_connection
        self.paused = False
        self.conn = None
        self.reg = 0

    def show(self):
        """Put it on the taskbar. False when there is no session bus (or the
        name is taken); no tray to register with is no error."""
        from gi.repository import Gio, GLib
        if self.conn is not None:
            return True
        conn = None
        try:
            conn = self.connect()
            info = Gio.DBusNodeInfo.new_for_xml(TRAY_XML).interfaces[0]
            self.reg = conn.register_object(TRAY_PATH, info, self._call, self._get, None)
            reply = conn.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                   "RequestName", GLib.Variant("(su)", (self.name, 4)),     # 4: DO_NOT_QUEUE
                                   GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, 2000, None)
            if reply.unpack()[0] != 1:                                                # 1: PRIMARY_OWNER
                raise ValueError("%s is taken" % self.name)
        except (GLib.Error, ValueError) as e:
            print("kite-screenshot: tray: %s" % getattr(e, "message", e), file=sys.stderr)
            self.conn = conn
            self.hide()
            return False
        self.conn = conn
        conn.call(TRAY_WATCHER, TRAY_WATCHER_PATH, TRAY_WATCHER, "RegisterStatusNotifierItem",
                  GLib.Variant("(s)", (self.name,)), None, Gio.DBusCallFlags.NONE, 2000, None,
                  self._registered, None)
        return True

    @staticmethod
    def _registered(conn, result, _data):
        from gi.repository import GLib
        try:
            conn.call_finish(result)
        except GLib.Error:
            pass                                  # no tray here: the window and notification still stop it

    def set_paused(self, paused):
        if paused == self.paused:
            return
        self.paused = paused
        if self.conn is not None and self.kind == TRAY_PAUSE:
            for signal_name in ("NewIcon", "NewToolTip"):
                try:
                    self.conn.emit_signal(None, TRAY_PATH, TRAY_ITEM, signal_name, None)
                except Exception:                 # noqa: BLE001 - GLib.Error: the bus is gone
                    pass

    def hide(self):
        """Off the taskbar: the object goes and the connection closes, which
        gives the name back (the tray sees NameOwnerChanged)."""
        conn, self.conn = self.conn, None
        if conn is None:
            return
        try:
            if self.reg:
                conn.unregister_object(self.reg)
            conn.close_sync(None)
        except Exception:                         # noqa: BLE001 - GLib.Error: already closed
            pass
        self.reg = 0

    def properties(self):
        return tray_properties(self.kind, self.paused)

    def _get(self, _conn, _sender, _path, _iface, prop):
        from gi.repository import GLib
        if prop not in TRAY_TYPES:
            return None
        return GLib.Variant(TRAY_TYPES[prop], self.properties()[prop])

    def _call(self, _conn, _sender, _path, _iface, method, _params, invocation):
        from gi.repository import GLib
        invocation.return_value(None)
        if method == "Activate":
            # after the answer has gone out, and outside this connection's
            # handler (Stop takes the item away)
            GLib.idle_add(lambda: (self.on_activate(), False)[1])
