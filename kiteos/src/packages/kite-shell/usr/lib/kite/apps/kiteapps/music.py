"""Music: the library, the queue and the MPRIS data, as plain Python (no GTK,
no GStreamer) so that it can be tested on its own. kite-music does the
playing (GStreamer playbin), the reading of tags (GStreamer's discoverer)
and the window.

The library is cached in ~/.cache/kite/music/library.json: a start reads
it and only looks again at files whose size or time changed (one stat per
file, no tag reading), so a start with a large library is quick.
"""
import hashlib
import os
import random
import re
import urllib.parse

from . import common

AUDIO_EXTS = {".mp3", ".m4a", ".m4b", ".aac", ".mp4", ".flac", ".ogg", ".oga", ".opus", ".wav", ".wave",
              ".aif", ".aiff", ".aifc", ".wma", ".ape", ".wv", ".mka", ".mpc", ".mp2", ".spx", ".alac"}
COVER_NAMES = ("cover", "folder", "front", "album", "albumart", "albumartsmall")
COVER_EXTS = (".jpg", ".jpeg", ".png", ".webp")
MIME_TYPES = ("audio/mpeg", "audio/mp3", "audio/x-mp3", "audio/mp4", "audio/x-m4a", "audio/m4a", "audio/aac",
              "audio/x-aac", "audio/flac", "audio/x-flac", "audio/ogg", "audio/x-vorbis+ogg", "audio/vorbis",
              "audio/opus", "audio/x-opus+ogg", "audio/x-wav", "audio/wav", "audio/vnd.wave", "audio/x-aiff",
              "audio/aiff", "audio/x-ms-wma", "audio/x-ape", "audio/ape", "audio/x-wavpack",
              "audio/x-matroska", "audio/x-musepack", "audio/x-speex+ogg")
CACHE_VERSION = 1
UNKNOWN_ARTIST = "Unknown artist"
UNKNOWN_ALBUM = "Unknown album"
REPEAT_MODES = ("off", "all", "one")


# ------------------------------------------------------------------ paths --
def cache_dir():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "kite", "music")


def library_path():
    return os.path.join(cache_dir(), "library.json")


def settings_path():
    return os.path.join(common.config_dir(), "music.json")


def music_folder(home=None):
    """~/Music, or the XDG music folder when user-dirs.dirs names one."""
    home = home or os.path.expanduser("~")
    try:
        with open(os.path.join(home, ".config", "user-dirs.dirs"), encoding="utf-8") as f:
            for line in f:
                m = re.match(r'\s*XDG_MUSIC_DIR="(.*)"', line)
                if m:
                    return m.group(1).replace("$HOME", home)
    except OSError:
        pass
    return os.path.join(home, "Music")


def is_audio(path):
    name = os.path.basename(path)
    return not name.startswith(".") and os.path.splitext(name)[1].lower() in AUDIO_EXTS


def natural_key(text):
    """Every second part is a number. (Not asked with isdigit(): "²" says yes
    and is none, and int() refuses what is thousands of figures long: a song's
    title comes from anybody, and one of them would leave no list at all.)"""
    return [(int(p[:18]) if n % 2 else p) for n, p in enumerate(re.split(r"(\d+)", (text or "").casefold()))]


def walk(folders):
    """Every audio file under FOLDERS (hidden folders skipped, each file once),
    in a natural order."""
    seen, out = set(), []
    for top in folders:
        for root, dirs, files in os.walk(top):
            dirs[:] = sorted((d for d in dirs if not d.startswith(".")), key=natural_key)
            for name in sorted(files, key=natural_key):
                path = os.path.join(root, name)
                if is_audio(path) and path not in seen:
                    seen.add(path)
                    out.append(path)
    return out


def folders_of(folders):
    """Every folder under FOLDERS (hidden ones skipped): what the file
    monitors watch."""
    out = []
    for top in folders:
        for root, dirs, _files in os.walk(top):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            out.append(root)
    return out


def find_cover(folder, names=None):
    """cover.jpg, folder.jpg (any case, .jpg/.png) beside the songs, or None."""
    try:
        names = names if names is not None else os.listdir(folder)
    except OSError:
        return None
    best = None
    for name in names:
        stem, ext = os.path.splitext(name.lower())
        if ext in COVER_EXTS and stem in COVER_NAMES:
            rank = COVER_NAMES.index(stem)
            if best is None or rank < best[0]:
                best = (rank, name)
    return os.path.join(folder, best[1]) if best else None


def art_cache_path(album_key, ext=".jpg"):
    digest = hashlib.sha1(album_key.encode("utf-8", "surrogatepass")).hexdigest()[:20]
    return os.path.join(cache_dir(), "covers", digest + ext)


def image_ext(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ".jpg"


# ------------------------------------------------------------------- tags --
def parse_number(value):
    """3, "3", "3/12", "03 of 12" -> 3; nothing usable -> 0."""
    if isinstance(value, int):
        return max(0, value)
    m = re.match(r"\s*(\d+)", str(value or ""))
    return int(m.group(1)) if m else 0


def parse_year(value):
    """"2019-05-01", "2019", 2019 or a date object -> 2019; else 0."""
    year = getattr(value, "year", None)
    if isinstance(year, int):
        return year
    m = re.search(r"(\d{4})", str(value or ""))
    return int(m.group(1)) if m else 0


def title_from_name(path):
    """The title a song without tags gets: its file name, a leading track
    number and separators taken off ("03 - Blue Song.mp3" -> "Blue Song")."""
    stem = os.path.splitext(os.path.basename(path))[0]
    from kitefiles import names
    stem = names.shown(stem)
    cleaned = re.sub(r"^\s*\d{1,3}(?:\s*[-._)]\s*|\s+)(?=\S)", "", stem).replace("_", " ").strip()
    return cleaned or stem


def make_track(path, tags, duration=0.0, art=None, stat=None):
    """A library entry from TAGS (GStreamer tag names -> values, as the
    discoverer gives them) and the file's size and time."""
    from kitefiles import names

    def text(*tag_names):
        for n in tag_names:
            v = tags.get(n)
            if isinstance(v, (list, tuple)):
                v = ", ".join(str(x) for x in v if str(x).strip())
            if v is not None and str(v).strip():
                return names.shown(str(v).strip())
        return ""
    artist = text("artist")
    album_artist = text("album-artist") or artist
    return {
        "path": path,
        "title": text("title") or title_from_name(path),
        "artist": artist or UNKNOWN_ARTIST,
        "album": text("album") or UNKNOWN_ALBUM,
        "album_artist": album_artist or UNKNOWN_ARTIST,
        "genre": text("genre"),
        "track": parse_number(tags.get("track-number")),
        "disc": parse_number(tags.get("album-disc-number")),
        "year": parse_year(tags.get("datetime") or tags.get("date")),
        "duration": round(float(duration or 0), 3),
        "art": art or "",
        "mtime": int(stat.st_mtime) if stat else 0,
        "size": int(stat.st_size) if stat else 0,
    }


def album_key(track):
    return "%s\n%s" % (track.get("album_artist", "").casefold(), track.get("album", "").casefold())


def share_album_art(tracks):
    """A song with no cover of its own takes its album's (the first song with
    one), so that every song of the album shows it in Quick settings too. Songs
    that do not say what album they are of have none in common."""
    tracks = list(tracks)
    art = {}
    for t in tracks:
        if t.get("art") and t.get("album") != UNKNOWN_ALBUM:
            art.setdefault(album_key(t), t["art"])
    for t in tracks:
        if not t.get("art") and album_key(t) in art and t.get("album") != UNKNOWN_ALBUM:
            t["art"] = art[album_key(t)]
    return tracks


def is_stale(track, stat):
    return track is None or track.get("mtime") != int(stat.st_mtime) or track.get("size") != int(stat.st_size)


def plan_scan(paths, cached, stat=os.stat):
    """Which of PATHS need their tags read (new or changed since the cache)
    and which cached entries are still good. -> (to_read, keep: {path: track})"""
    to_read, keep = [], {}
    for path in paths:
        try:
            st = stat(path)
        except OSError:
            continue
        old = cached.get(path)
        if is_stale(old, st):
            to_read.append(path)
        else:
            keep[path] = old
    return to_read, keep


# ------------------------------------------------------------------ cache --
def load_library(path=None):
    data = common.load_json(path or library_path())
    if not isinstance(data, dict) or data.get("version") != CACHE_VERSION:
        return {}
    tracks = data.get("tracks")
    return {p: t for p, t in tracks.items() if isinstance(t, dict) and not _borrowed_art(t)} \
        if isinstance(tracks, dict) else {}


def _borrowed_art(track):
    """Has TRACK, of no album, the picture that KiteOS 2026.12.17 and older
    gave to all such songs? It is left out, so it is read again, by itself."""
    if track.get("album") != UNKNOWN_ALBUM or not track.get("art"):
        return False
    shared = os.path.splitext(os.path.basename(art_cache_path(album_key(track))))[0]
    return os.path.splitext(os.path.basename(track["art"]))[0] == shared


def save_library(tracks, path=None):
    common.save_json(path or library_path(), {"version": CACHE_VERSION, "tracks": tracks})


# ------------------------------------------------------------------ views --
def song_key(t):
    return (natural_key(t.get("title")), natural_key(t.get("artist")))


def album_order(t):
    return (t.get("disc") or 0, t.get("track") or 0, natural_key(t.get("title")))


def songs(tracks):
    return sorted(tracks, key=song_key)


def albums(tracks):
    """Albums: [{"key", "title", "artist", "year", "art", "tracks"}], by
    title; each album's songs in disc and track order."""
    groups = {}
    for t in tracks:
        groups.setdefault(album_key(t), []).append(t)
    out = []
    for key, items in groups.items():
        items.sort(key=album_order)
        first = items[0]
        out.append({"key": key, "title": first.get("album") or UNKNOWN_ALBUM,
                    "artist": first.get("album_artist") or UNKNOWN_ARTIST,
                    "year": max((t.get("year") or 0) for t in items),
                    "art": next((t["art"] for t in items if t.get("art")), ""),
                    "tracks": items})
    out.sort(key=lambda a: (natural_key(a["title"]), natural_key(a["artist"])))
    return out


def artists(tracks):
    """Artists by name: [{"name", "albums": [album dicts], "tracks"}]."""
    groups = {}
    for t in tracks:
        groups.setdefault((t.get("album_artist") or UNKNOWN_ARTIST), []).append(t)
    out = []
    for name, items in groups.items():
        alb = albums(items)
        alb.sort(key=lambda a: (a["year"] or 9999, natural_key(a["title"])))
        out.append({"name": name, "albums": alb, "tracks": [t for a in alb for t in a["tracks"]]})
    out.sort(key=lambda a: (a["name"] == UNKNOWN_ARTIST, natural_key(a["name"])))
    return out


def matches(track, text):
    """Every word of TEXT is in the title, artist, album or album artist."""
    words = (text or "").casefold().split()
    hay = " ".join(str(track.get(k, "")) for k in ("title", "artist", "album", "album_artist", "genre")).casefold()
    return all(w in hay for w in words)


def search(tracks, text):
    return [t for t in tracks if matches(t, text)] if (text or "").strip() else list(tracks)


def fmt_time(seconds):
    """3:07, 1:02:03; a negative or unknown time is 0:00."""
    s = int(max(0, seconds or 0))
    h, rest = divmod(s, 3600)
    m, s = divmod(rest, 60)
    return "%d:%02d:%02d" % (h, m, s) if h else "%d:%02d" % (m, s)


def total_time(tracks):
    """"12 songs, 48 min" style summary length: "48 min" or "1 h 12 min"."""
    minutes = int(round(sum(t.get("duration") or 0 for t in tracks) / 60))
    h, m = divmod(minutes, 60)
    return "%d h %d min" % (h, m) if h else "%d min" % m


def count(n, one, many):
    return "%d %s" % (n, one if n == 1 else many)


# ------------------------------------------------------------------ queue --
class Queue:
    """What plays next. ITEMS keep the order they were added in; ORDER is the
    play order (a shuffled copy of 0..n-1 when shuffle is on); POS is where
    in ORDER we are (-1: nothing chosen)."""

    def __init__(self, rng=None):
        self.items, self.order, self.pos = [], [], -1
        self.shuffle, self.repeat = False, "off"
        self.rng = rng or random.Random()

    def __len__(self):
        return len(self.items)

    def set(self, items, start=0):
        """Play ITEMS, starting at items[start] (with shuffle on, it plays
        first and the rest follow in a shuffled order)."""
        self.items = list(items)
        self.order = list(range(len(self.items)))
        if not self.items:
            self.pos = -1
            return None
        start = min(max(0, start), len(self.items) - 1)
        if self.shuffle:
            self._shuffle_from(start)
        else:
            self.pos = start
        return self.current()

    def _shuffle_from(self, first):
        rest = [i for i in range(len(self.items)) if i != first]
        self.rng.shuffle(rest)
        self.order = ([first] if first is not None else []) + rest
        self.pos = 0 if first is not None else (0 if self.order else -1)

    def current(self):
        return self.items[self.order[self.pos]] if 0 <= self.pos < len(self.order) else None

    def _following(self, auto):
        """(pos, reshuffle) of what follows, or (None, False) at the end."""
        if not self.order:
            return None, False
        if auto and self.repeat == "one" and self.pos >= 0:
            return self.pos, False
        if self.pos + 1 < len(self.order):
            return self.pos + 1, False
        if self.repeat in ("all", "one"):          # Next by hand in "one" still moves on
            return 0, self.shuffle and len(self.order) > 1
        return None, False

    def peek_next(self, auto=True):
        """What would play next, without moving (for gapless playback). After
        the last song with repeat all and shuffle on, the new round is not
        known yet: None (the gap is the price of a fresh shuffle)."""
        pos, reshuffle = self._following(auto)
        if pos is None or reshuffle:
            return None
        return self.items[self.order[pos]]

    def next(self, auto=False):
        """Move on; AUTO means the song ended by itself (repeat one replays
        it). Returns the new current item, or None at the end of the queue."""
        pos, reshuffle = self._following(auto)
        if pos is None:
            return None
        if reshuffle:
            last = self.order[-1]
            self._shuffle_from(None)
            if len(self.order) > 1 and self.order[0] == last:     # no song twice in a row
                self.order[0], self.order[1] = self.order[1], self.order[0]
            pos = 0
        self.pos = pos
        return self.current()

    def previous(self):
        if not self.order:
            return None
        if self.pos > 0:
            self.pos -= 1
        elif self.repeat in ("all", "one"):
            self.pos = len(self.order) - 1
        return self.current()

    def has_next(self):
        return self._following(False)[0] is not None

    def has_previous(self):
        return bool(self.order) and (self.pos > 0 or self.repeat in ("all", "one"))

    def set_shuffle(self, on):
        """Shuffle on: the song now playing stays, the rest is shuffled after
        it. Off: back to the order the songs were added in, at the same song."""
        on = bool(on)
        if on == self.shuffle:
            return
        self.shuffle = on
        here = self.order[self.pos] if 0 <= self.pos < len(self.order) else None
        if on:
            if self.items:
                self._shuffle_from(here if here is not None else 0)
        else:
            self.order = list(range(len(self.items)))
            self.pos = here if here is not None else -1

    def cycle_repeat(self):
        self.repeat = REPEAT_MODES[(REPEAT_MODES.index(self.repeat) + 1) % len(REPEAT_MODES)]
        return self.repeat

    def view(self):
        """The items in play order (what the queue panel lists)."""
        return [self.items[i] for i in self.order]

    def jump(self, view_index):
        if 0 <= view_index < len(self.order):
            self.pos = view_index
        return self.current()

    def append(self, items):
        """Add ITEMS at the end (in play order too)."""
        base = len(self.items)
        self.items.extend(items)
        self.order.extend(range(base, base + len(items)))

    def insert_next(self, items):
        """Play ITEMS right after the current song."""
        base = len(self.items)
        self.items.extend(items)
        at = self.pos + 1 if self.pos >= 0 else len(self.order)
        self.order[at:at] = list(range(base, base + len(items)))

    def remove(self, view_index):
        """Take the song at VIEW_INDEX out; the current one stays current
        (taking out the current one moves to the song after it)."""
        if not 0 <= view_index < len(self.order):
            return
        gone = self.order.pop(view_index)
        self.items.pop(gone)
        self.order = [i - 1 if i > gone else i for i in self.order]
        if view_index < self.pos:
            self.pos -= 1
        if self.pos >= len(self.order):
            self.pos = len(self.order) - 1 if self.repeat == "off" else (0 if self.order else -1)
        if not self.order:
            self.pos = -1

    def clear(self):
        self.items, self.order, self.pos = [], [], -1

    def state(self):
        """For music.json: the queue survives a restart (paths only)."""
        return {"items": self.items, "order": self.order, "pos": self.pos,
                "shuffle": self.shuffle, "repeat": self.repeat}

    def restore(self, data, exists=os.path.exists):
        """Back from state(), leaving out files that are gone."""
        items = data.get("items") or []
        order = data.get("order") or list(range(len(items)))
        if sorted(order) != list(range(len(items))):
            order = list(range(len(items)))
        pos = data.get("pos", -1)
        here = order[pos] if isinstance(pos, int) and 0 <= pos < len(order) else None
        keep = [i for i in range(len(items)) if exists(items[i])]
        remap = {old: new for new, old in enumerate(keep)}
        self.items = [items[i] for i in keep]
        self.order = [remap[i] for i in order if i in remap]
        self.pos = self.order.index(remap[here]) if here in remap else (0 if self.order else -1)
        self.shuffle = bool(data.get("shuffle"))
        self.repeat = data.get("repeat") if data.get("repeat") in REPEAT_MODES else "off"


# ------------------------------------------------------------------ MPRIS --
MPRIS_NAME = "org.mpris.MediaPlayer2.kitemusic"
MPRIS_PATH = "/org/mpris/MediaPlayer2"
MPRIS_ROOT = "org.mpris.MediaPlayer2"
MPRIS_PLAYER = "org.mpris.MediaPlayer2.Player"
IDENTITY = "Music"
DESKTOP_ENTRY = "kite-music"
NO_TRACK = "/org/mpris/MediaPlayer2/TrackList/NoTrack"

LOOP_OF_REPEAT = {"off": "None", "all": "Playlist", "one": "Track"}
REPEAT_OF_LOOP = {v: k for k, v in LOOP_OF_REPEAT.items()}


def file_uri(path):
    return "file://" + urllib.parse.quote(os.fsencode(os.path.abspath(path)), safe="/")     # (bytes: any name)


def path_of_uri(uri):
    if uri.startswith("file://"):
        return os.fsdecode(urllib.parse.unquote_to_bytes(urllib.parse.urlparse(uri).path))
    return uri


def track_id(path):
    """A D-Bus object path that stands for this song (MPRIS mpris:trackid)."""
    return "/org/kiteos/Music/track/" + hashlib.sha1(path.encode("utf-8", "surrogatepass")).hexdigest()[:16]


def mpris_metadata(track):
    """MPRIS Metadata for TRACK as {key: (D-Bus signature, value)}; the app
    wraps each in a GLib.Variant. No track: only the NoTrack id."""
    if not track:
        return {"mpris:trackid": ("o", NO_TRACK)}
    md = {"mpris:trackid": ("o", track_id(track["path"])),
          "xesam:url": ("s", file_uri(track["path"])),
          "xesam:title": ("s", track.get("title") or title_from_name(track["path"]))}
    if track.get("artist") and track["artist"] != UNKNOWN_ARTIST:
        md["xesam:artist"] = ("as", [track["artist"]])
    if track.get("album_artist") and track["album_artist"] != UNKNOWN_ARTIST:
        md["xesam:albumArtist"] = ("as", [track["album_artist"]])
    if track.get("album") and track["album"] != UNKNOWN_ALBUM:
        md["xesam:album"] = ("s", track["album"])
    if track.get("track"):
        md["xesam:trackNumber"] = ("i", int(track["track"]))
    if track.get("disc"):
        md["xesam:discNumber"] = ("i", int(track["disc"]))
    if track.get("genre"):
        md["xesam:genre"] = ("as", [track["genre"]])
    if track.get("duration"):
        md["mpris:length"] = ("x", int(track["duration"] * 1_000_000))
    if track.get("art"):
        md["mpris:artUrl"] = ("s", file_uri(track["art"]))
    return md
