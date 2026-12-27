"""KiteOS Camera: the parts without GTK or GStreamer, so they are tested
without a screen or a camera (tests/shell/test_apps_camera.py).

  parse_caps(text)            the modes a camera offers, from its caps as text
  is_infrared(text, name)     a grey-only camera (face sign-in), not for pictures
  sizes(modes)                one choice per picture size, best mode for each
  auto_size(choices, power)   the size Camera picks by itself
  caps_string(mode)           the caps that ask the camera for a mode
  capture_path(folder, kind)  "Photo 2026-12-03 14-05-33.jpg", never overwriting
  newest_capture(folders)     the last photo or video, for the thumbnail
  classify_error(...)         busy, denied, gone, disk-full or failed
  state_text(state, name)     what the window says in each state
  Machine                     when the camera runs: shown, hidden, recording, errors
  Visibility                  why the window counts as out of sight
  parse_level(text)           the microphone's peak from a "level" message
  Prefs                       ~/.config/kite/camera.json
  screen_quarter(json)        the built-in screen's turn (wlr-randr --json)
  facings(pixels)             which cameras face away (the sharpest of two or more)
  image_turn(quarter, facing) quarter turns that keep a camera's picture upright
  video_direction(turns, mirror) / pixbuf_turn(turns)   for GStreamer / GdkPixbuf
"""
import os
import re
import time
from collections import namedtuple

from kiteapps import common

APP_ID = "org.kiteos.Camera"
DESKTOP_ID = "kite-camera"                   # kite-camera.desktop; also the Wayland app id

PHOTO, VIDEO = "photo", "video"
PHOTO_EXT, VIDEO_EXT = ".jpg", ".mp4"
JPEG_QUALITY = 92
TIMERS = (0, 3, 10)                          # seconds before a photo is taken
MAX_FPS = 30                                 # 60 fps doubles the cost for little gain in a call or a clip
MIN_FPS = 10                                 # sizes slower than this only when nothing else exists
SMOOTH_FPS = 24                              # Automatic wants at least this
AUTO_MAX = (1920, 1080)                      # Automatic never goes above Full HD
SAVING_MAX = (1280, 720)                     # ... nor above HD in Battery saver and Balanced
FULL_POWER = ("full", "ac")                  # /run/kite/power values that allow Full HD

# Grey-only formats: an infrared camera, made for face sign-in (kite-face).
GREY_FORMATS = {"GREY", "GRAY8", "Y8", "Y8I", "Y10", "Y12", "Y16", "GRAY16_LE", "GRAY16_BE", "L8"}
# Sizes offered when a source takes any size (a test source): the usual ones.
STANDARD_SIZES = ((1920, 1080), (1280, 720), (640, 480))
NAMES = {(3840, 2160): "4K", (2560, 1440): "QHD", (1920, 1080): "Full HD", (1280, 720): "HD",
         (640, 480): "VGA", (320, 240): "QVGA"}

Mode = namedtuple("Mode", "kind format width height fps rate")
# kind "raw" (video/x-raw) or "jpeg" (image/jpeg); format the raw format (YUY2,
# NV12 ...) or ""; fps a float; rate the same as GStreamer writes it ("30/1").


# ------------------------------------------------------------------ caps --
def _split(text, sep):
    """Split TEXT at SEP outside {}, [], <>, () and quotes."""
    out, depth, quote, cur = [], 0, False, []
    for ch in text:
        if quote:
            cur.append(ch)
            if ch == '"':
                quote = False
            continue
        if ch == '"':
            quote = True
        elif ch in "{[<(":
            depth += 1
        elif ch in "}]>)":
            depth = max(0, depth - 1)
        elif ch == sep and depth == 0:
            out.append("".join(cur).strip())
            cur = []
            continue
        cur.append(ch)
    tail = "".join(cur).strip()
    if tail:
        out.append(tail)
    return out


def _strip_type(value):
    """'(int)1280' -> '1280'; '(fraction){ 30/1, 15/1 }' -> '{ 30/1, 15/1 }'."""
    value = value.strip()
    m = re.match(r"^\(\s*[A-Za-z0-9_]+\s*\)\s*(.*)$", value, re.S)
    return m.group(1).strip() if m else value


def _fraction(text):
    text = text.strip().strip('"')
    try:
        if "/" in text:
            n, d = text.split("/", 1)
            n, d = int(n), int(d)
            return (n / d if d else 0.0), "%d/%d" % (n, d)
        return float(text), "%d/1" % int(float(text))
    except ValueError:
        return None


def _values(text):
    """A field's value as ("one", v), ("list", [v...]) or ("range", lo, hi)."""
    text = _strip_type(text)
    if text.startswith("{") and text.endswith("}"):
        return ("list", [_strip_type(v) for v in _split(text[1:-1], ",")])
    if text.startswith("[") and text.endswith("]"):
        parts = [_strip_type(v) for v in _split(text[1:-1], ",")]
        if len(parts) >= 2:
            return ("range", parts[0], parts[1])
    return ("one", text)


def parse_structures(text):
    """[(media type, {field: raw value})] of a caps string."""
    out = []
    for struct in _split(text or "", ";"):
        parts = _split(struct, ",")
        if not parts:
            continue
        media = re.sub(r"\(.*\)$", "", parts[0]).strip()      # drop caps features "(memory:DMABuf)"
        fields = {}
        for part in parts[1:]:
            if "=" in part:
                key, value = part.split("=", 1)
                fields[key.strip()] = value.strip()
        out.append((media, fields))
    return out


def _ints(raw):
    v = _values(raw)
    try:
        if v[0] == "one":
            return ("one", [int(v[1])])
        if v[0] == "list":
            return ("one", [int(x) for x in v[1]])
        return ("range", int(v[1]), int(v[2]))
    except ValueError:
        return ("one", [])


def _rates(raw):
    """[(fps, "n/d")] the field offers; a range gives its top (at most MAX_FPS) and MAX_FPS."""
    v = _values(raw or "30/1")
    if v[0] == "range":
        lo, hi = _fraction(v[1]), _fraction(v[2])
        if not hi:
            return []
        picks = [hi] if hi[0] <= MAX_FPS else [(float(MAX_FPS), "%d/1" % MAX_FPS)]
        if lo and lo[0] > picks[0][0]:
            picks = [hi]
        return [p for p in picks if p[0] > 0]
    vals = v[1] if v[0] == "list" else [v[1]]
    out = []
    for x in vals:
        fr = _fraction(x)
        if fr and fr[0] > 0:
            out.append(fr)
    return out


def parse_caps(text):
    """Every (kind, format, width, height, fps) a camera offers, from
    Gst.Caps.to_string() of its device. Compressed streams other than
    MJPEG (H.264 cameras) and grey-only formats are left out."""
    modes = []
    for media, fields in parse_structures(text):
        if media == "video/x-raw":
            kind = "raw"
            fv = _values(fields.get("format", ""))
            formats = fv[1] if fv[0] == "list" else [fv[1]] if fv[0] == "one" else []
            formats = [f.strip('"') for f in formats if f and f.strip('"') not in GREY_FORMATS]
            if not formats:
                continue
        elif media == "image/jpeg":
            kind, formats = "jpeg", [""]
        else:
            continue
        ws, hs = _ints(fields.get("width", "")), _ints(fields.get("height", ""))
        if ws[0] == "range" or hs[0] == "range":
            wlo, whi = (ws[1], ws[2]) if ws[0] == "range" else (min(ws[1] or [0]), max(ws[1] or [0]))
            hlo, hhi = (hs[1], hs[2]) if hs[0] == "range" else (min(hs[1] or [0]), max(hs[1] or [0]))
            pairs = [(w, h) for w, h in STANDARD_SIZES if wlo <= w <= whi and hlo <= h <= hhi]
        else:
            pairs = list(zip(ws[1], hs[1])) if len(ws[1]) == len(hs[1]) else \
                [(w, h) for w in ws[1] for h in hs[1]]
        for w, h in pairs:
            if w <= 0 or h <= 0:
                continue
            for fps, rate in _rates(fields.get("framerate")):
                for fmt in formats:
                    modes.append(Mode(kind, fmt, w, h, round(fps, 3), rate))
    return modes


def is_infrared(text, name=""):
    """True for a camera with grey formats only (or IR in its name): the
    infrared camera beside a laptop's ordinary one, used for face sign-in."""
    raw = []
    for media, fields in parse_structures(text):
        if media == "video/x-raw":
            fv = _values(fields.get("format", ""))
            raw += [f.strip('"') for f in (fv[1] if fv[0] == "list" else [fv[1]])]
        elif media == "image/jpeg":
            raw.append("MJPG")
    grey = bool(raw) and set(raw) <= GREY_FORMATS
    return grey or bool(re.search(r"\b(IR|infrared)\b", name or "", re.I))


# Preferred raw formats (cheapest to convert first); anything else after them.
RAW_ORDER = ("YUY2", "NV12", "I420", "YV12", "UYVY", "YVYU", "BGRx", "RGBx", "BGR", "RGB")


def best_mode(modes, width, height, max_fps=MAX_FPS):
    """The mode to ask for at WIDTH x HEIGHT: the highest frame rate up to
    MAX_FPS (the slowest above it when none is that low); at the same rate an
    uncompressed one (no JPEG to decode for each frame) before MJPEG."""
    here = [m for m in modes if m.width == width and m.height == height]
    if not here:
        return None
    low = [m for m in here if m.fps <= max_fps + 0.01]
    if low:
        top = max(m.fps for m in low)
        pick = [m for m in low if abs(m.fps - top) < 0.01]
    else:
        top = min(m.fps for m in here)
        pick = [m for m in here if abs(m.fps - top) < 0.01]

    def order(m):
        if m.kind == "jpeg":
            return (1, 0)
        return (0, RAW_ORDER.index(m.format) if m.format in RAW_ORDER else len(RAW_ORDER))
    return sorted(pick, key=order)[0]


def sizes(modes, max_fps=MAX_FPS):
    """One choice per picture size, the largest first: [(width, height, Mode)].
    Sizes slower than MIN_FPS are left out unless there is nothing else."""
    seen = sorted({(m.width, m.height) for m in modes}, key=lambda s: (-s[0] * s[1], -s[0]))
    out = [(w, h, best_mode(modes, w, h, max_fps)) for w, h in seen]
    smooth = [c for c in out if c[2].fps >= MIN_FPS]
    return smooth or out


def auto_cap(power):
    """The largest size Automatic takes in a power mode (/run/kite/power):
    Full HD in Best performance and on the charger, HD in Balanced and in
    Battery saver (a 1080p camera usually sends MJPEG, decoded in software
    for every frame). True / False stand for saving / full."""
    if power is True:
        power = "saving"
    elif power is False or power is None:
        power = "full"
    return AUTO_MAX if power in FULL_POWER else SAVING_MAX


def auto_size(choices, power="full"):
    """Automatic: the largest size that runs smoothly (SMOOTH_FPS or more),
    up to auto_cap(power); else the smoothest there is."""
    if not choices:
        return None
    cap = auto_cap(power)
    for c in choices:
        if c[0] * c[1] <= cap[0] * cap[1] and c[2].fps >= SMOOTH_FPS:
            return c
    fitting = [c for c in choices if c[0] * c[1] <= cap[0] * cap[1]]
    pool = fitting or choices
    return sorted(pool, key=lambda c: (-c[2].fps, -c[0] * c[1]))[0]


def find_size(choices, key):
    """The choice saved as "1280x720", or None."""
    for c in choices or []:
        if size_key(c[0], c[1]) == key:
            return c
    return None


def size_key(width, height):
    return "%dx%d" % (width, height)


def _ratio(width, height):
    a, b = width, height
    while b:
        a, b = b, a % b
    rw, rh = width // a, height // a
    return {(8, 5): "16:10", (683, 384): "16:9", (85, 48): "16:9"}.get((rw, rh), "%d:%d" % (rw, rh))


def size_label(width, height, fps=None):
    """'1280 × 720 · HD · 30 fps' for the menu."""
    parts = ["%d × %d" % (width, height)]
    name = NAMES.get((width, height))
    parts.append(name or _ratio(width, height))
    if fps:
        parts.append("%s fps" % (("%d" % round(fps)) if abs(fps - round(fps)) < 0.05 else "%.1f" % fps))
    return " · ".join(parts)


def short_size(width, height):
    """'Full HD', or '1280 × 800' for a size without a name."""
    return NAMES.get((width, height)) or "%d × %d" % (width, height)


def caps_string(mode):
    if mode.kind == "jpeg":
        return "image/jpeg,width=%d,height=%d,framerate=%s" % (mode.width, mode.height, mode.rate)
    return "video/x-raw,format=%s,width=%d,height=%d,framerate=%s" % (
        mode.format, mode.width, mode.height, mode.rate)


def bitrate_kbps(width, height, fps):
    """H.264 bit rate for a clip: about 0.14 bits a pixel, 800 to 12000 kbit/s
    (720p30: about 3.9 Mbit/s, 1080p30: about 8.7 Mbit/s)."""
    kbps = int(width * height * max(1.0, min(fps or 30, 60)) * 0.14 / 1000)
    return max(800, min(12000, kbps))


def clean_name(name):
    """'Integrated Camera: Integrated C' -> 'Integrated Camera' (V4L2 cuts the
    card name at 31 characters and the provider repeats it after a colon)."""
    name = (name or "").strip()
    if ":" in name:
        head, tail = [s.strip() for s in name.split(":", 1)]
        if head and (not tail or head.startswith(tail) or tail.startswith(head[:len(tail)])):
            name = head
    return name or "Camera"


# ----------------------------------------------------------------- files --
def capture_path(folder, kind, now=None, exists=os.path.exists):
    """'Photo 2026-12-03 14-05-33.jpg' / 'Video ... .mp4' in FOLDER, never
    overwriting (a second one in the same second gets ' (2)')."""
    stamp = time.strftime("%Y-%m-%d %H-%M-%S", time.localtime(now))
    word, ext = ("Photo", PHOTO_EXT) if kind == PHOTO else ("Video", VIDEO_EXT)
    path = os.path.join(folder, "%s %s%s" % (word, stamp, ext))
    n = 2
    while exists(path):
        path = os.path.join(folder, "%s %s (%d)%s" % (word, stamp, n, ext))
        n += 1
    return path


def special_dir(kind, home=None, environ=None):
    """~/Pictures/Camera or ~/Videos/Camera, following user-dirs.dirs
    (XDG_PICTURES_DIR, XDG_VIDEOS_DIR) when it says otherwise."""
    environ = os.environ if environ is None else environ
    home = home or os.path.expanduser("~")
    key = "XDG_PICTURES_DIR" if kind == PHOTO else "XDG_VIDEOS_DIR"
    base = environ.get(key)
    if not base:
        conf = environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
        try:
            with open(os.path.join(conf, "user-dirs.dirs"), encoding="utf-8") as f:
                for line in f:
                    m = re.match(r'\s*%s\s*=\s*"(.*)"\s*$' % key, line)
                    if m:
                        base = os.path.normpath(m.group(1).replace("$HOME", home))
        except OSError:
            pass
    if not base or os.path.normpath(base) == os.path.normpath(home):
        base = os.path.join(home, "Pictures" if kind == PHOTO else "Videos")
    return os.path.join(base, "Camera")


def capture_kind(path):
    ext = os.path.splitext(path or "")[1].lower()
    return PHOTO if ext in (".jpg", ".jpeg", ".png") else VIDEO if ext in (".mp4", ".mkv", ".webm") else None


def newest_capture(folders):
    """The newest photo or video in FOLDERS (Camera's own names only), or None."""
    best, best_t = None, -1.0
    for folder in folders:
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if not (name.startswith("Photo ") or name.startswith("Video ")) or not capture_kind(name):
                continue
            path = os.path.join(folder, name)
            try:
                t = os.stat(path).st_mtime
            except OSError:
                continue
            if t > best_t:
                best, best_t = path, t
    return best


def thumbnail_path(uri, cache=None):
    """Where the freedesktop thumbnail of URI goes (~/.cache/thumbnails/normal)."""
    import hashlib
    cache = cache or os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(cache, "thumbnails", "normal", hashlib.md5(uri.encode()).hexdigest() + ".png")


# --------------------------------------------------------------- timers --
def next_timer(current):
    """Off, 3 s, 10 s, off ... (the timer button)."""
    try:
        i = TIMERS.index(current)
    except ValueError:
        return TIMERS[0]
    return TIMERS[(i + 1) % len(TIMERS)]


def timer_label(seconds):
    return "Timer off" if not seconds else "Timer: %d s" % seconds


def countdown(seconds):
    """The numbers shown before the photo: 3, 2, 1."""
    return list(range(int(seconds), 0, -1)) if seconds and seconds > 0 else []


def format_elapsed(seconds):
    s = max(0, int(seconds))
    h, rest = divmod(s, 3600)
    m, s = divmod(rest, 60)
    return "%d:%02d:%02d" % (h, m, s) if h else "%d:%02d" % (m, s)


# --------------------------------------------------------- microphone --
def parse_level(text):
    """The loudest channel's peak in dB from a "level" element message
    (Gst.Structure.to_string()), or None. GStreamer 1.22 and later write
    "peak=(GValueArray)< -1.9, -2.0 >", older ones "(double){ ... }"."""
    m = re.search(r"\bpeak=\([A-Za-z]+\)\s*[{<]([^}>]*)[}>]", text or "") or \
        re.search(r"\bpeak=\(double\)\s*([-+0-9.einfINF]+)", text or "")
    if not m:
        return None
    vals = []
    for part in m.group(1).split(","):
        try:
            vals.append(float(part.strip()))
        except ValueError:
            continue
    return max(vals) if vals else None


def level_fraction(db, floor=-60.0):
    """dB (-60 .. 0) to 0 .. 1 for the meter."""
    if db is None or db != db:                 # NaN
        return 0.0
    return max(0.0, min(1.0, (db - floor) / -floor))


# ---------------------------------------------------------------- errors --
NONE, STARTING, LIVE, RECORDING, SAVING, PAUSED = "none", "starting", "live", "recording", "saving", "paused"
BUSY, DENIED, GONE, FAILED = "busy", "denied", "gone", "failed"
ERRORS = (BUSY, DENIED, GONE, FAILED)

# GStreamer's resource error codes (Gst.ResourceError)
_NOT_FOUND, _BUSY, _OPEN_READ, _OPEN_WRITE, _OPEN_RW, _READ, _NO_SPACE, _NOT_AUTHORIZED = 3, 4, 5, 6, 7, 9, 14, 15


def classify_error(domain, code, text=""):
    """BUSY (another app has it), DENIED (no permission), GONE (unplugged),
    "disk-full", "cannot-save" or FAILED, from a GStreamer error's domain
    ("gst-resource-error-quark" ...), code and words (message and debug)."""
    low = (text or "").lower()
    resource = "resource" in (domain or "")
    if "no space" in low or (resource and code == _NO_SPACE):
        return "disk-full"
    if "busy" in low or (resource and code == _BUSY):
        return BUSY
    if "permission denied" in low or "not permitted" in low or (resource and code == _NOT_AUTHORIZED):
        return DENIED
    if "no such device" in low or "no such file" in low or (resource and code == _NOT_FOUND):
        return GONE
    if resource and code == _OPEN_WRITE:
        return "cannot-save"
    return FAILED


def state_text(state, name="the camera", other=None, fixed_size=False):
    """(icon, title, text, button label or None) the window shows in STATE.
    FIXED_SIZE: a picture size was chosen (not Automatic); a camera that
    does not start then offers Automatic."""
    name = name or "the camera"
    if state == NONE:
        return ("camera-disabled-symbolic", "No camera found",
                "Connect a camera. On some laptops the built-in camera is switched off with a key or a "
                "slider: switch it on, and Camera starts by itself.", None)
    if state == BUSY:
        return ("camera-disabled-symbolic", "The camera is in use",
                "Another app is using %s. Close the camera there, then try again." % name, "Try again")
    if state == DENIED:
        return ("camera-disabled-symbolic", "Camera access was refused",
                "This account may not use %s. Signing out and back in usually puts that right." % name,
                "Try again")
    if state == GONE:
        text = "%s was disconnected. Plug it in again and Camera carries on." % _cap(name)
        return ("camera-disabled-symbolic", "The camera was disconnected", text,
                ("Use %s" % other) if other else None)
    if state == FAILED:
        if fixed_size:
            return ("camera-disabled-symbolic", "The camera could not start",
                    "%s did not start at the picture size chosen in Camera settings." % _cap(name),
                    "Use Automatic")
        return ("camera-disabled-symbolic", "The camera could not start",
                "%s did not start. Try again, or choose another size in Camera settings." % _cap(name),
                "Try again")
    if state == PAUSED:
        return ("camera-photo-symbolic", "Camera paused", "The camera is off while Camera is out of sight.",
                None)
    return ("camera-photo-symbolic", "Starting the camera…", None, None)


def _cap(text):
    return text[:1].upper() + text[1:] if text else text


# -------------------------------------------------------- state machine --
class Machine:
    """When the camera runs. Each event returns the actions the window must
    take, in order:

      "start"   build the preview pipeline and play it
      "stop"    stop and drop the pipeline (the camera's light goes out)
      "record"  play the pipeline again with a recorder in it
      "finish"  end the recording (the file is closed properly), then
                finished() is called

    The camera runs only while the window is in sight (Visibility), a camera
    is there, and no error is shown. A recording is finished, never thrown
    away: hiding the window, sleep, an unplugged camera all save it first."""

    RUNNING = (STARTING, LIVE, RECORDING)

    def __init__(self):
        self.state = NONE
        self.visible = False
        self.camera = False
        self.pending = None

    def _go(self, state, *actions):
        self.state = state
        return list(actions)

    def running(self):
        return self.state in self.RUNNING or self.state == SAVING

    def show(self):
        self.visible = True
        if self.state in (PAUSED, NONE) and self.camera:
            return self._go(STARTING, "start")
        return []

    def hide(self):
        self.visible = False
        if self.state in (STARTING, LIVE):
            return self._go(PAUSED, "stop")
        if self.state == RECORDING:
            return self._go(SAVING, "finish")
        return []

    def set_camera(self, present):
        """The chosen camera is there (plugged in, found) or not."""
        was, self.camera = self.camera, bool(present)
        if present and not was:
            if self.state in (NONE, GONE, PAUSED):
                return self._go(STARTING, "start") if self.visible else self._go(PAUSED)
            return []
        if not present and was:
            if self.state == RECORDING:
                return self._go(GONE, "finish")
            if self.state in (STARTING, LIVE):
                return self._go(GONE, "stop")
            if self.state == PAUSED:
                return self._go(NONE)
        return []

    def started(self):
        if self.state == STARTING:
            return self._go(LIVE)
        return []

    def error(self, kind):
        kind = kind if kind in ERRORS else FAILED
        if self.state == RECORDING:
            return self._go(kind, "finish")
        if self.state in (STARTING, LIVE):
            return self._go(kind, "stop")
        if self.state == SAVING:
            self.pending = kind                   # shown once the file is closed
        return []

    def record(self):
        if self.state == LIVE:
            return self._go(RECORDING, "record")
        return []

    def stop_recording(self):
        if self.state == RECORDING:
            return self._go(SAVING, "finish")
        return []

    def finished(self):
        """The recording is saved (or given up). What next depends on why it ended."""
        if self.state == SAVING:
            pending, self.pending = self.pending, None
            if pending:
                return self._go(pending)
            if self.visible and self.camera:
                return self._go(STARTING, "start")
            return self._go(PAUSED if self.camera else NONE)
        return []                                 # an error state stays until retry()

    def retry(self):
        if self.state in ERRORS or self.state == NONE:
            if self.camera and self.visible:
                return self._go(STARTING, "start")
            return self._go(PAUSED if self.camera else NONE)
        return []

    def restart(self):
        """Another camera or size was chosen."""
        if self.state in (STARTING, LIVE):
            return self._go(STARTING, "stop", "start")
        if self.state in ERRORS or self.state in (NONE, PAUSED):
            return self.retry()
        return []


class Visibility:
    """Why the window counts as out of sight. The camera runs only while
    there is no reason: "unmapped" (closed or not shown yet), "minimised"
    (the compositor said so), "unpainted" (the compositor stopped asking for
    frames: another desktop, the screen off),
    "locked" (the lock screen is there), "sleep" (logind's PrepareForSleep)."""

    def __init__(self):
        self.reasons = {"unmapped"}

    @property
    def visible(self):
        return not self.reasons

    def set(self, reason, on):
        """Returns True when the answer to `visible` changed."""
        before = self.visible
        if on:
            self.reasons.add(reason)
        else:
            self.reasons.discard(reason)
        return before != self.visible


# ------------------------------------------------------------ settings --
class Prefs:
    """~/.config/kite/camera.json: the camera last used, a size per camera,
    the mirror and sound choices, the timer and the mode."""
    DEFAULTS = {"camera": "", "sizes": {}, "mirror_preview": True, "mirror_saved": False, "sound": True,
                "timer": 0, "mode": PHOTO}

    def __init__(self, path=None):
        self.path = path or os.path.join(common.config_dir(), "camera.json")
        data = common.load_json(self.path)
        self.data = data if isinstance(data, dict) else {}

    def get(self, key):
        value = self.data.get(key, self.DEFAULTS.get(key))
        default = self.DEFAULTS.get(key)
        if default is not None and not isinstance(value, type(default)):
            return default
        if key == "timer" and value not in TIMERS:
            return 0
        if key == "mode" and value not in (PHOTO, VIDEO):
            return PHOTO
        return value

    def set(self, key, value):
        if self.data.get(key) != value:
            self.data[key] = value
            self.save()

    def size_for(self, camera_id):
        return (self.get("sizes") or {}).get(camera_id, "auto")

    def set_size(self, camera_id, key):
        sizes = dict(self.get("sizes") or {})
        if key in (None, "auto"):
            sizes.pop(camera_id, None)
        else:
            sizes[camera_id] = key
        self.set("sizes", sizes)

    def save(self):
        try:
            common.save_json(self.path, self.data)
        except OSError:
            pass


POWER_FILE = "/run/kite/power"


def power_file():
    return os.environ.get("KITE_POWER_FILE", POWER_FILE)


def power_mode(path=None):
    """saving, balanced, ac or full (kite-power); "full" when it cannot be
    read (a system without kite-power)."""
    try:
        with open(path or power_file(), encoding="utf-8") as f:
            return f.read().strip() or "full"
    except OSError:
        return "full"


def power_saving(path=None):
    return power_mode(path) == "saving"


# ------------------------------------------------------------ test source --
TEST_CAPS = ("video/x-raw, format=(string)YUY2, width=(int)1920, height=(int)1080, framerate=(fraction)5/1; "
             "video/x-raw, format=(string)YUY2, width=(int)1280, height=(int)720, framerate=(fraction){ 30/1, 15/1 }; "
             "video/x-raw, format=(string)YUY2, width=(int)640, height=(int)480, framerate=(fraction){ 30/1, 15/1 }; "
             "image/jpeg, width=(int)1920, height=(int)1080, framerate=(fraction){ 30/1, 15/1 }; "
             "image/jpeg, width=(int)1280, height=(int)720, framerate=(fraction){ 60/1, 30/1 }")


def test_setup(environ=None):
    """KITE_CAMERA_TEST, for a computer without a camera (the test VM):
    "videotestsrc" (or "1") one fake camera, ",2" a second one, ",busy" /
    ",denied" / ",failed" its first start fails that way, ",tone" a test tone
    in place of the microphone. Returns None when unset."""
    environ = os.environ if environ is None else environ
    raw = (environ.get("KITE_CAMERA_TEST") or "").strip()
    if not raw or raw == "0":
        return None
    words = [w.strip() for w in raw.split(",") if w.strip()]
    out = {"count": 1, "fail": None, "tone": False}
    for w in words:
        if w == "2":
            out["count"] = 2
        elif w == "none":
            out["count"] = 0
        elif w in (BUSY, DENIED, FAILED):
            out["fail"] = w
        elif w == "tone":
            out["tone"] = True
    return out


# ---- the picture upright when the screen turns (owner, 2026-12-10) ----
# A tablet's cameras turn with it: with the screen turned, a camera's picture
# is turned the other way, so it is turned back here (as a phone does). The
# screen's turn is its output transform (wlr-randr); a camera that faces away
# turns its picture one way, one that faces the person the other (Android's
# sensor-orientation rule). FRONT_SIGN / BACK_SIGN give those directions.
SCREEN_QUARTERS = {"normal": 0, "90": 1, "180": 2, "270": 3,
                   "flipped": 0, "flipped-90": 1, "flipped-180": 2, "flipped-270": 3}
INTERNAL_SCREENS = ("eDP", "LVDS", "DSI")
FRONT_SIGN, BACK_SIGN = 1, -1


def screen_quarter(text):
    """The built-in screen's turn in quarters (0 to 3) from `wlr-randr --json`;
    0 when there is none or the text is not understood."""
    import json
    try:
        outputs = json.loads(text or "[]")
    except ValueError:
        return 0
    for out in outputs if isinstance(outputs, list) else []:
        if not isinstance(out, dict) or not out.get("enabled", True):
            continue
        if str(out.get("name", "")).split("-")[0] in INTERNAL_SCREENS:
            return SCREEN_QUARTERS.get(str(out.get("transform", "normal")), 0)
    return 0


def facings(pixels):
    """"front" or "back" for each camera, given each one's largest picture in
    pixels. Firmware rarely says (the Fujitsu's says "unknown"), so: one camera
    faces the person (a laptop's); of two or more, the sharpest faces away, as
    on tablets and phones, and the rest face the person."""
    if len(pixels) < 2:
        return ["front"] * len(pixels)
    best = max(range(len(pixels)), key=lambda i: pixels[i])
    return ["back" if i == best else "front" for i in range(len(pixels))]


def image_turn(quarter, facing):
    """Quarter turns clockwise that keep the picture upright on a screen turned
    QUARTER quarters, for a camera FACING "front" or "back"."""
    sign = BACK_SIGN if facing == "back" else FRONT_SIGN
    return (sign * int(quarter)) % 4


# GStreamer's video-direction for a turn (clockwise quarters) and then a mirror
# left to right on the screen.
DIRECTIONS = {(0, False): "identity", (1, False): "90r", (2, False): "180", (3, False): "90l",
              (0, True): "horiz", (1, True): "ul-lr", (2, True): "vert", (3, True): "ur-ll"}


def video_direction(turns, mirror):
    return DIRECTIONS[(int(turns) % 4, bool(mirror))]


def pixbuf_turn(turns):
    """GdkPixbuf.PixbufRotation's angle (counter-clockwise degrees) for TURNS
    clockwise quarter turns."""
    return (360 - 90 * (int(turns) % 4)) % 360
