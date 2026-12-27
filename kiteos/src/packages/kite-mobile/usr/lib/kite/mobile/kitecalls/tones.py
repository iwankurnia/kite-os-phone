"""Which sound for calls, texts and alarms: one of KiteOS's, or one of a person's own.

A sound of one's own is a copy: the first half minute of a song, as a plain WAV file in
~/.local/share/kite/sounds. So it rings when the song is deleted, its card taken out or
its format something that takes seconds to begin, and the half minute can lie where the
phone rings from before the first sign-in (kite-waiting). What a setting holds is the
name of one of ours, or the path of such a copy. A copy that is gone rings as the
usual one (sound.Player's SPARE).

No GTK here. take() decodes and takes a second or two: on a thread."""
import array
import os
import re
import sys
import wave

from . import conf

HERE = os.path.dirname(os.path.abspath(__file__))
SHARE = os.path.normpath(os.path.join(HERE, "..", "..", "..", "..", "share", "kite", "sounds", "phone"))
RINGTONES = (("breeze", "Breeze"), ("marimba", "Marimba"), ("classic", "Classic"), ("dawn", "Dawn"))
TEXTS = (("text", "Two notes"), ("drop", "Drop"), ("wood", "Wood"))
RATE = 48000
SECONDS = {"ring": 30, "text": 5}       # an alarm is a "ring", too
LEAD = 20                               # s of silence at a song's beginning that are left out
QUIET = 0.02                            # of the loudest: still silence
FADE = 0.4                              # s
MOST = 40                               # copies of one kind


def folder(kind):
    return os.path.join(conf._base("XDG_DATA_HOME", ".local/share"), "kite", "sounds", kind)


def is_own(value):
    return isinstance(value, str) and value.startswith("/")


def name_of(path):
    return os.path.splitext(os.path.basename(path))[0]


def title(value, ours):
    """What a setting is called: ours by OURS, ((name, title), ...)."""
    if is_own(value):
        return name_of(value) if os.path.isfile(value) else "%s (gone)" % name_of(value)
    return dict(ours).get(value, ours[0][1])


def own(kind):
    """[(path, title)] of the copies there are."""
    try:
        names = os.listdir(folder(kind))
    except OSError:
        return []
    return sorted(((os.path.join(folder(kind), n), name_of(n)) for n in names if n.endswith(".wav")), key=lambda s: s[1].casefold())


# --------------------------------------------------------------- copying --
class Unplayable(ValueError):
    """No sound that this phone can play, or only silence."""


class TooMany(ValueError):
    """So many copies that one has to go first."""


def decode(path, seconds):
    """The first SECONDS of a sound or a film's sound as numbers, one channel."""
    import gi
    gi.require_version("Gst", "1.0")
    from gi.repository import Gst
    if not Gst.is_initialized():
        Gst.init(None)
    line = Gst.parse_launch('filesrc name=file ! decodebin caps="audio/x-raw" expose-all-streams=false ! audioconvert ! audioresample ! '
                            "audio/x-raw,format=S16LE,rate=%d,channels=1 ! appsink name=end sync=false max-buffers=50" % RATE)
    line.get_by_name("file").set_property("location", path)
    end, out, most = line.get_by_name("end"), array.array("h"), seconds * RATE
    try:
        line.set_state(Gst.State.PLAYING)
        idle = 0
        while len(out) < most and idle < 20:        # 5 s without a word
            sample = end.emit("try-pull-sample", Gst.SECOND // 4)
            if sample is None:
                if end.get_property("eos") or line.get_bus().pop_filtered(Gst.MessageType.ERROR) is not None:
                    break
                idle += 1
                continue
            idle = 0
            buffer = sample.get_buffer()
            out.frombytes(buffer.extract_dup(0, buffer.get_size() & ~1))
    finally:
        line.set_state(Gst.State.NULL)
    if sys.byteorder == "big":
        out.byteswap()
    return out[:most]


def loudest(part):
    return max(max(part), -min(part)) if part else 0


def cut(sound, seconds):
    """Without the silence before it, no longer than SECONDS, soft at its end, and loud enough to be heard."""
    top = loudest(sound)
    if top < 300:
        raise Unplayable
    step, at = RATE // 50, 0
    while loudest(sound[at:at + step]) < top * QUIET:
        at += step
    sound = sound[at:at + seconds * RATE]
    louder = min(4.0, 29000 / max(1, loudest(sound)))
    if louder > 1.3:
        sound = array.array("h", [int(v * louder) for v in sound])
    if len(sound) == seconds * RATE:                # cut off in the middle
        fade = int(FADE * RATE)
        for i in range(fade):
            sound[-1 - i] = sound[-1 - i] * i // fade
    return sound


def file_name(words):
    """A song's title as a file's name."""
    words = re.sub(r"[/\\\x00-\x1f\u2066-\u2069]", " ", str(words or "")).strip(". ")
    while len(words.encode()) > 120:
        words = words[:-1]
    return " ".join(words.split()) or "My sound"


def take(source, words, kind):
    """The copy of SOURCE, called WORDS -> its path. Unplayable, or OSError without room."""
    if not os.path.isfile(source):
        raise FileNotFoundError(source)
    sound = cut(decode(source, SECONDS[kind] + LEAD), SECONDS[kind])
    place = folder(kind)
    os.makedirs(place, mode=0o700, exist_ok=True)
    data, name, number = sound.tobytes(), file_name(words), 1
    while True:
        path = os.path.join(place, name + (" %d" % number if number > 1 else "") + ".wav")
        if not os.path.exists(path):
            break
        if same(path, data):
            return path
        number += 1
    if len(own(kind)) >= MOST:
        raise TooMany
    try:
        with open(path + ".new", "wb") as f:
            with wave.open(f, "wb") as w:
                w.setparams((1, 2, RATE, 0, "NONE", ""))
                w.writeframes(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(path + ".new", path)
    except OSError:
        if os.path.exists(path + ".new"):
            os.unlink(path + ".new")
        raise
    return path


def same(path, data):
    try:
        with wave.open(path, "rb") as w:
            return w.getnframes() * 2 == len(data) and w.readframes(w.getnframes()) == data
    except (OSError, EOFError, wave.Error):
        return False


# ------------------------------------------------------- Music's files --
def songs():
    """[(path, title, second line)] of what Music shows, by title. Its tags come from Music's own
    list; a file it has not read yet is there with its name."""
    apps = os.environ.get("KITE_APPS_DIR") or os.path.normpath(os.path.join(HERE, "..", "..", "apps"))
    if apps not in sys.path:
        sys.path.append(apps)
    from kiteapps import common, music
    known = music.load_library()
    more = common.load_json(music.settings_path(), {})
    folders = more.get("folders") if isinstance(more, dict) else None
    folders = [f for f in folders if isinstance(f, str)] if isinstance(folders, list) else [music.music_folder()]
    out = []
    for path in dict.fromkeys(music.walk(folders)):
        track = known.get(path) or {}
        out.append((path, track.get("title") or music.title_from_name(path), track.get("artist") or ""))
    return sorted(out, key=lambda s: s[1].casefold())
