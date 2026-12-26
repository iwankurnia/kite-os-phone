"""Sound Recorder's data, with no GTK and no GStreamer (tested by
tests/shell/test_apps_recorder.py): where recordings go and what they are
called, the GStreamer description per format, the list of recordings, the
choice when the window is closed while recording, and the repair of a WAV
file whose recording was cut short.

Recordings go to Music/Recordings (`xdg-user-dir MUSIC`), named as Windows'
Sound Recorder names them: "Recording.mp3", then "Recording (2).mp3" ...

Formats (owner, 2026-12-20: MP3 the default, also Opus and WAV):
- MP3: lamemp3enc at a constant bit rate, frames straight to the file (no
  container). Every frame stands alone, so a recording cut short (the app
  killed, the power gone) plays up to its last frame, and its length is
  right from its size without a Xing header.
- Opus: opusenc in Ogg. Ogg is written page by page; a cut-short file plays
  up to its last whole page (about the last second may be lost), and players
  find its length by reading the last page.
- WAV: 16-bit PCM. Its header holds the sizes, written again only at the
  end; a cut-short WAV is repaired the next time Sound Recorder opens (the
  recording in progress is noted in ~/.local/state/kite/recorder.json, and
  repair_wav() sets the sizes from the file's length).
The file is written in 8 KiB pieces (filesink buffer-size), so a cut loses
at most a fraction of a second.
"""
import os
import re
import struct
import time

from . import common, shots

FOLDER = "Recordings"
WORD = "Recording"
FORMATS = (("mp3", "MP3"), ("opus", "Opus"), ("wav", "WAV"))
EXT = {"mp3": ".mp3", "opus": ".opus", "wav": ".wav"}
DEFAULT_FORMAT = "mp3"
QUALITIES = (("medium", "Medium"), ("high", "High"), ("best", "Best"))
DEFAULT_QUALITY = "high"
BITRATE = {"mp3": {"medium": 128, "high": 192, "best": 256},         # kbit/s
           "opus": {"medium": 48, "high": 96, "best": 160}}
RATE = 48000
AUDIO_EXTS = (".mp3", ".opus", ".ogg", ".oga", ".wav", ".m4a", ".flac", ".aac", ".wma")
SPEEDS = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0)
LEVEL_INTERVAL_MS = 50          # the level meter's messages, while it is shown
FILE_BUFFER = 8192              # bytes the file is written in

IDLE, RECORDING, PAUSED, STOPPING = "idle", "recording", "paused", "stopping"


# ---------------------------------------------------------------- places --
def recordings_dir(env=None, home=None):
    """Music/Recordings (the XDG music folder when it is set)."""
    return os.path.join(shots.user_dir("MUSIC", "Music", env, home), FOLDER)


def state_path():
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "kite", "recorder.json")


def settings_path():
    return os.path.join(common.config_dir(), "recorder.json")


def load_settings(path=None):
    data = common.load_json(path or settings_path(), {})
    fmt = data.get("format") if data.get("format") in EXT else DEFAULT_FORMAT
    quality = data.get("quality") if data.get("quality") in dict(QUALITIES) else DEFAULT_QUALITY
    device = data.get("device") if isinstance(data.get("device"), str) else ""
    speed = data.get("speed") if data.get("speed") in SPEEDS else 1.0
    return {"format": fmt, "quality": quality, "device": device, "speed": speed}


def _stem(name):
    base, ext = os.path.splitext(name)
    return base if ext.lower() in AUDIO_EXTS else None


def next_name(folder, fmt=DEFAULT_FORMAT):
    """'Recording.mp3' in an empty FOLDER, then 'Recording (2).mp3' and so
    on: the first number free in any audio format (so a name in the list is
    never there twice)."""
    taken = set()
    try:
        for name in os.listdir(folder):
            stem = _stem(name)
            if stem is not None:
                taken.add(stem.lower())
    except OSError:
        pass
    ext = EXT.get(fmt, ".mp3")
    if WORD.lower() not in taken:
        return WORD + ext
    n = 2
    while ("%s (%d)" % (WORD, n)).lower() in taken:
        n += 1
    return "%s (%d)%s" % (WORD, n, ext)


def valid_new_name(name):
    """A rename the file system takes: no '/', not empty, not '.' or '..'."""
    name = (name or "").strip()
    return bool(name) and "/" not in name and "\0" not in name and name not in (".", "..")


def renamed_path(path, new_stem):
    """PATH with its name (not its extension) changed to NEW_STEM."""
    folder, name = os.path.split(path)
    return os.path.join(folder, new_stem.strip() + os.path.splitext(name)[1])


# ---------------------------------------------------------- the pipeline --
def gst_quote(text):
    return '"%s"' % str(text).replace("\\", "\\\\").replace('"', '\\"')


def encoder(fmt, quality):
    if fmt == "opus":
        return "opusenc bitrate=%d ! oggmux" % (BITRATE["opus"][quality] * 1000)
    if fmt == "wav":
        return "wavenc"
    return "lamemp3enc target=bitrate cbr=true bitrate=%d" % BITRATE["mp3"][quality]


def pipeline_description(fmt, quality, path, device="", source=None):
    """The gst-launch description of a recording. The pieces the app holds
    by name: `fade` (a volume with a controller: a 15 ms fade at a pause and
    a resume, so a join never clicks), `level` (the meter), `gate` (where a
    pause's audio is left out and the time after it moved up, so a pause
    leaves no gap) and `sink`. SOURCE replaces the microphone (tests)."""
    if source is None:
        source = 'pulsesrc client-name="Sound Recorder"' + (" device=%s" % gst_quote(device) if device else "")
        source += " ! audio/x-raw,channels=[1,2]"
    raw = "audio/x-raw,rate=%d" % RATE + (",format=S16LE" if fmt == "wav" else "")
    return ("%s ! audioconvert ! audioresample ! %s ! volume name=fade ! "
            "level name=level interval=%d post-messages=true ! identity name=gate ! %s ! "
            "filesink name=sink location=%s buffer-size=%d"
            % (source, raw, LEVEL_INTERVAL_MS * 1000000, encoder(fmt, quality), gst_quote(path), FILE_BUFFER))


# ------------------------------------------------------- the close choice --
def close_choice(state):
    """What closing the window does: 'ask' while a recording runs or is
    paused (Stop and save / Keep recording), 'wait' while it is being
    finished, else 'close'."""
    if state in (RECORDING, PAUSED):
        return "ask"
    if state == STOPPING:
        return "wait"
    return "close"


def close_answer(answer):
    """The dialog's answer -> (stop the recording?, close the window?)."""
    if answer == "stop":
        return True, True
    return False, False               # "keep", or the dialog closed: keep recording, keep the window


# ------------------------------------------------------- the recordings --
def list_recordings(folder):
    """[{"path", "name", "mtime", "size"}] of the audio files in FOLDER,
    newest first."""
    out = []
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return out
    for e in entries:
        stem = _stem(e.name)
        if stem is None or e.name.startswith("."):
            continue
        try:
            st = e.stat()
        except OSError:
            continue
        if not e.is_file():
            continue
        out.append({"path": e.path, "name": stem, "mtime": st.st_mtime, "size": st.st_size})
    out.sort(key=lambda r: (-r["mtime"], r["name"].lower()))
    return out


def length_text(seconds):
    """'0:05', '12:34', '1:02:03'."""
    seconds = int(max(0, seconds or 0) + 0.5)
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return "%d:%02d:%02d" % (h, m, s) if h else "%d:%02d" % (m, s)


def clock_text(seconds):
    """The big time while recording: '00:01:05'."""
    seconds = int(max(0, seconds or 0))
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return "%02d:%02d:%02d" % (h, m, s)


def date_text(mtime, now=None):
    """'Today, 14:05', 'Yesterday, 09:30', '3 Dec 2026, 18:00'."""
    now = time.time() if now is None else now
    t, today = time.localtime(mtime), time.localtime(now)
    from kitefiles import names
    clock = names.clock(t)
    if t[:3] == today[:3]:
        return "Today, " + clock
    if t[:3] == time.localtime(now - 86400)[:3]:
        return "Yesterday, " + clock
    return "%d %s %d, %s" % (t.tm_mday, time.strftime("%b", t), t.tm_year, clock)


def speed_text(speed):
    return ("%g" % speed) + "×"


def wav_seconds(path):
    """A WAV file's length from its header (None if it is not one)."""
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return None
    if head[:4] != b"RIFF" or head[8:12] != b"WAVE":
        return None
    pos, rate_bytes, size = 12, 0, None
    while pos + 8 <= len(head):
        cid, n = head[pos:pos + 4], struct.unpack("<I", head[pos + 4:pos + 8])[0]
        if cid == b"fmt ":
            rate_bytes = struct.unpack("<I", head[pos + 16:pos + 20])[0]
        elif cid == b"data":
            size = n
            break
        pos += 8 + n + (n & 1)
    if not rate_bytes or size is None:
        return None
    return size / rate_bytes


def mp3_cbr_seconds(path, kbps):
    try:
        return os.path.getsize(path) * 8 / (kbps * 1000)
    except OSError:
        return None


def repair_wav(path):
    """Set the RIFF and data sizes of a WAV file whose recording was cut
    short (written as 0 or as a guess at the start) from the file's real
    length. True when something was changed."""
    try:
        with open(path, "r+b") as f:
            head = f.read(4096)
            if head[:4] != b"RIFF" or head[8:12] != b"WAVE":
                return False
            total = os.fstat(f.fileno()).st_size
            pos = 12
            while pos + 8 <= len(head):
                cid, n = head[pos:pos + 4], struct.unpack("<I", head[pos + 4:pos + 8])[0]
                if cid == b"data":
                    data = total - (pos + 8)
                    changed = n != data or struct.unpack("<I", head[4:8])[0] != total - 8
                    if changed:
                        f.seek(4)
                        f.write(struct.pack("<I", total - 8))
                        f.seek(pos + 4)
                        f.write(struct.pack("<I", data))
                    return changed
                pos += 8 + n + (n & 1)
    except OSError:
        return False
    return False


def note_recording(path, fmt):
    common.save_json(state_path(), {"recording": path, "format": fmt, "started": time.time()})


def clear_note():
    try:
        os.unlink(state_path())
    except FileNotFoundError:
        pass


def recover():
    """At start: a recording that was in progress when the app stopped (it
    was killed, the power went). Its file is kept; a WAV is repaired.
    Returns the path or None."""
    data = common.load_json(state_path(), {})
    path = data.get("recording") if isinstance(data, dict) else None
    clear_note()
    if not path or not os.path.isfile(path):
        return None
    if os.path.getsize(path) == 0:
        try:
            os.unlink(path)
        except OSError:
            pass
        return None
    if path.endswith(".wav"):
        repair_wav(path)
    return path


def sanitise_device(name):
    return name if re.fullmatch(r"[\w.:@+-]+", name or "") else ""
