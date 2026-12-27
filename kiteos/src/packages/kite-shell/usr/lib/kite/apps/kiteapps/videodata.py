"""KiteOS Video: the parts without GTK or GStreamer, so they are tested
without a screen (tests/shell/test_apps_video.py).

  find_subtitles(video)       subtitle files next to a video, best first
  subtitle_label(video, sub)  what the menu calls one of them
  track_label(kind, n, tags)  "English · Commentary" for an audio or text track
  format_time(seconds)        "4:05", "1:02:03"
  Resume                      where each video was left (~/.config/kite/video.json)
  mpris_metadata(...)         the MPRIS Metadata dict for the shell's now-playing card
"""
import os
import time
from urllib.parse import quote

from kitefiles import names

from kiteapps import common, imglist

APP_ID = "org.kiteos.Video"
DESKTOP_ID = "kite-video"                    # kite-video.desktop; also the Wayland app id
MPRIS_NAME = "org.mpris.MediaPlayer2.kitevideo"
MPRIS_IDENTITY = "Video"
TRACK_ID = "/org/kiteos/Video/Track"

SUBTITLE_EXTS = (".srt", ".ass", ".ssa", ".vtt", ".sub", ".idx", ".sup")     # words before pictures
VIDEO_EXTS = (".mp4", ".m4v", ".mkv", ".webm", ".avi", ".mov", ".qt", ".ts", ".mts", ".m2ts",
              ".mpg", ".mpeg", ".ogv", ".ogg", ".3gp", ".flv", ".wmv", ".asf", ".divx", ".vob")

# Resume: only when there is something worth going back to, as Windows' player.
RESUME_MIN = 30.0            # seconds in before a place is kept
RESUME_END = 0.95            # past this share of the video it counts as watched
RESUME_KEEP = 200            # newest places kept

# ISO 639 codes the menus name; others are shown as the code itself.
LANGUAGES = {
    "en": "English", "eng": "English", "id": "Indonesian", "ind": "Indonesian", "in": "Indonesian",
    "ms": "Malay", "msa": "Malay", "may": "Malay", "nl": "Dutch", "nld": "Dutch", "dut": "Dutch",
    "de": "German", "deu": "German", "ger": "German", "fr": "French", "fra": "French", "fre": "French",
    "es": "Spanish", "spa": "Spanish", "it": "Italian", "ita": "Italian", "pt": "Portuguese",
    "por": "Portuguese", "ja": "Japanese", "jpn": "Japanese", "ko": "Korean", "kor": "Korean",
    "zh": "Chinese", "zho": "Chinese", "chi": "Chinese", "ar": "Arabic", "ara": "Arabic",
    "ru": "Russian", "rus": "Russian", "hi": "Hindi", "hin": "Hindi", "th": "Thai", "tha": "Thai",
    "vi": "Vietnamese", "vie": "Vietnamese", "jv": "Javanese", "jav": "Javanese",
    "su": "Sundanese", "sun": "Sundanese", "tl": "Tagalog", "tgl": "Tagalog", "fil": "Filipino",
}


def language_name(code):
    code = (code or "").strip()
    if not code or code.lower() in ("und", "unknown", "mis", "mul", "zxx"):
        return ""
    return LANGUAGES.get(code.lower(), code)


# ------------------------------------------------------------- subtitles --
def find_subtitles(video, names=None):
    """Subtitle files beside VIDEO with its name: film.srt, film.en.srt,
    film.English.ass ... (any case of the extension). The file with exactly
    the video's name comes first, then the others by name. Of film.idx and
    film.sub (pictures, VobSub) only the .idx, which names the languages and
    the colours. NAMES is the folder's listing (os.listdir when None)."""
    folder = os.path.dirname(os.path.abspath(video))
    base = os.path.splitext(os.path.basename(video))[0]
    if names is None:
        try:
            names = os.listdir(folder)
        except OSError:
            return []
    exact, tagged = [], []
    low_base, lower = base.lower(), {n.lower() for n in names}
    for name in names:
        stem, ext = os.path.splitext(name)
        if ext.lower() not in SUBTITLE_EXTS:
            continue
        low = stem.lower()
        if (ext.lower() == ".sub" and low + ".idx" in lower) or (ext.lower() == ".idx" and low + ".sub" not in lower):
            continue
        if low == low_base:
            exact.append(name)
        elif low.startswith(low_base + ".") and len(low) > len(low_base) + 1:
            tagged.append(name)
    order = sorted(exact, key=lambda n: SUBTITLE_EXTS.index(os.path.splitext(n)[1].lower())) + \
        sorted(tagged, key=imglist.natural_key)
    return [os.path.join(folder, n) for n in order]


def subtitle_label(video, sub):
    """film.en.srt beside film.mp4 -> "English (file)"; film.srt -> "film.srt"."""
    base = os.path.splitext(os.path.basename(video))[0]
    stem = os.path.splitext(os.path.basename(sub))[0]
    tag = stem[len(base) + 1:] if stem.lower().startswith(base.lower() + ".") else ""
    if tag:
        parts = [p for p in tag.split(".") if p]
        return "%s (file)" % " · ".join(language_name(p) or names.shown(p) for p in parts)
    return names.base(sub)


def picture_label(video, sub, language, others):
    """One language of a subtitle file with pictures: film.idx -> "English (file)". OTHERS: has it more than one?"""
    name = language_name(language)
    label = subtitle_label(video, sub)
    if not name or (label.endswith(" (file)") and not others):
        return label
    return "%s (file)" % name if not label.endswith(" (file)") else "%s · %s" % (name, label)


def track_label(kind, number, tags=None):
    """KIND "audio" or "subtitle"; NUMBER counts from 1; TAGS: language,
    title, codec (any may be missing)."""
    tags = tags or {}
    lang = language_name(tags.get("language"))
    title = (tags.get("title") or "").strip()
    parts = [p for p in (lang, title) if p]
    if lang and title and title.lower() == lang.lower():
        parts = [lang]
    if not parts:
        parts = ["%s %d" % ("Track" if kind == "audio" else "Subtitles", number)]
    codec = (tags.get("codec") or "").strip()
    text = " · ".join(parts)
    return "%s (%s)" % (text, codec) if codec and kind == "audio" else text


def is_subtitle(path):
    return os.path.splitext(path)[1].lower() in SUBTITLE_EXTS


# -------------------------------------------------------------- controls --
CONTROLS_MAX = 720           # the control card's widest, in full screen and in a large window
CONTROLS_MARGIN = 16         # its gap to the window's sides and bottom (video.css)


def controls_width(window_width):
    """Width of the control card with its side margins: the window's width
    up to CONTROLS_MAX plus the margins, so a full screen of 1920 px gets a
    calm centred card, not a bar from edge to edge."""
    return max(0, min(int(window_width), CONTROLS_MAX + 2 * CONTROLS_MARGIN))


CONTROLS_NARROW = 560        # card width (margins in) below which the volume slider folds into a button


def controls_narrow(card_width):
    """True when a card this wide (controls_width) is too narrow for the
    volume slider beside the buttons and for the buttons centred on the
    card: the slider goes into a pop-over under a volume button and the
    buttons simply share the line, so a phone-wide window still shows them all."""
    return card_width < CONTROLS_NARROW


# ---------------------------------------------------------------- drawing --
GPU_DRIVERS = ("i915", "xe", "amdgpu", "radeon", "nouveau", "nvidia", "panfrost", "panthor", "lima", "msm", "v3d", "etnaviv")


PICTURE = ("under", "gl", "cairo")          # how the picture gets on the screen, the cheapest first


def picture_kind(store=None, drm="/sys/class/drm", environ=None):
    """How the picture is drawn: "under" the window by the compositor
    (kiteapps/under.py), by "gl" in the window, or by "cairo", the processor.
    KITE_VIDEO_SINK says so for one start; "picture" in ~/.config/kite/video.json
    for good ("gl": the way of 2026.12.19 and before)."""
    environ = os.environ if environ is None else environ
    for want in (environ.get("KITE_VIDEO_SINK", ""), (store or {}).get("picture")):
        if want in PICTURE:
            return want
    return "under" if gpu_drawing(drm, environ) else "cairo"


def next_kind(kind):
    """The way to take when KIND did not work, or None. A phone's own way (kitemedia) is "own": cairo after it."""
    if kind not in PICTURE:
        return "cairo"
    after = PICTURE[PICTURE.index(kind) + 1:]
    return after[0] if after else None


def gpu_drawing(drm="/sys/class/drm", environ=None):
    """True when the picture should be drawn with GL: a real GPU driver
    (Intel, AMD, NVIDIA) has a render node. With none (a virtual machine,
    simpledrm) or LIBGL_ALWAYS_SOFTWARE, GL would be Mesa's software
    renderer, several times dearer than drawing with cairo."""
    environ = os.environ if environ is None else environ
    if environ.get("LIBGL_ALWAYS_SOFTWARE") not in (None, "", "0"):
        return False
    try:
        nodes = [n for n in os.listdir(drm) if n.startswith("renderD")]
    except OSError:
        return False
    for node in nodes:
        driver = os.path.join(drm, node, "device", "driver")
        if os.path.basename(os.path.realpath(driver)) in GPU_DRIVERS:
            return True
    return False


# ------------------------------------------------------------------ time --
def format_time(seconds):
    s = max(0, int(seconds or 0))
    h, rest = divmod(s, 3600)
    m, s = divmod(rest, 60)
    return "%d:%02d:%02d" % (h, m, s) if h else "%d:%02d" % (m, s)


def seek_target(position, delta, duration):
    """POSITION + DELTA (seconds), kept inside the video (and off its very end)."""
    target = max(0.0, position + delta)
    if duration and duration > 0:
        target = min(target, max(0.0, duration - 0.5))
    return target


def clamp_volume(v):
    return max(0.0, min(1.0, float(v)))


# ---------------------------------------------------------------- resume --
class Resume:
    """Where each video was left, with the volume and subtitle choice, in one
    JSON file written whole (only when something changes, never on a timer)."""

    def __init__(self, path=None):
        self.path = path or os.path.join(common.config_dir(), "video.json")
        self.data = common.load_json(self.path)
        if not isinstance(self.data.get("places"), dict):
            self.data["places"] = {}

    @staticmethod
    def key(path):
        return os.path.realpath(path)

    def position(self, path, duration=None):
        """Seconds to start PATH at (0: from the beginning)."""
        entry = self.data["places"].get(self.key(path))
        if not isinstance(entry, (list, tuple)) or not entry:
            return 0.0
        pos = float(entry[0])
        if pos < RESUME_MIN or (duration and pos >= duration * RESUME_END):
            return 0.0
        return pos

    def remember(self, path, position, duration, now=None):
        """Keep POSITION for PATH; forget it when near the start or the end."""
        key = self.key(path)
        places = self.data["places"]
        if position < RESUME_MIN or (duration and position >= duration * RESUME_END):
            changed = places.pop(key, None) is not None
        else:
            places[key] = [round(position, 1), int(now or time.time())]
            changed = True
            if len(places) > RESUME_KEEP:
                for old in sorted(places, key=lambda k: places[k][1])[:len(places) - RESUME_KEEP]:
                    del places[old]
        return changed

    def get(self, name, default=None):
        return self.data.get(name, default)

    def set(self, name, value):
        self.data[name] = value

    def save(self):
        try:
            common.save_json(self.path, self.data)
        except OSError:
            pass


# ----------------------------------------------------------------- MPRIS --
def mpris_metadata(path, duration_s=None, title=None):
    """The Metadata the shell's now-playing card reads (kiteshell/mpris.py)."""
    meta = {"mpris:trackid": TRACK_ID}
    if path:
        meta["xesam:title"] = title or names.shown(os.path.splitext(os.path.basename(path))[0])
        meta["xesam:url"] = "file://" + quote(os.fsencode(os.path.abspath(path)))
    if duration_s:
        meta["mpris:length"] = int(duration_s * 1000000)
    return meta
