"""One phone app in one KiteOS window: how scrcpy is started for it.

Each app gets its own virtual display on the phone (scrcpy --new-display
--start-app), sized like a phone screen (360 dp wide) and resized with the
window (--flex-display). The window's Wayland app id is phone.<id>.<package>
(SDL_APP_ID), and a .desktop file of the same name gives the taskbar and
Start the app's name and icon.

The display is a phone's 360 x 640 dp at the screen's own scale (160 dpi at
scale 1, 320 at 2), so text and buttons are the size of KiteOS's own; a
screen too short for 640 gets a shorter one. Android's own navigation bar
and taskbar are left off the display (right-click is Back).

Battery: the stream is decoded on the computer (scrcpy 5 uses the graphics
chip where it can). Frame rate and bit rate follow the power mode in
/run/kite/power, read when the app is opened:
  ac / full   30 fps, 4 Mbit/s
  balanced    30 fps, 4 Mbit/s
  saving      30 fps, 2 Mbit/s
30 at most (owner, 2026-12-08): over a busy 2.4 GHz link (an Infinix on
channel 1: ping 8 to 420 ms) 60 fps at 8 Mbit/s stuttered; half the frames
need half the air time. The bit rate follows the connection (bit_rate): a
cable gets 16 Mbit/s, Wi-Fi a tenth of the slower leg's sending speed (the
phone's or this computer's own Wi-Fi: 2 to 6 Mbit/s, 3 at most while this
computer is on 2.4 GHz); the power mode's rate above is the most it may have.
All of this is the Automatic frame rate; one chosen in Settings ("Maximum
frame rate", FPS_CHOICES) is used as it is, in every mode and on every link.
"""
import json
import subprocess
import os
import re

from . import adb as adbmod
from . import registry

POWER_FILE = os.environ.get("KITE_POWER_FILE", "/run/kite/power")

PROFILES = {
    "full": (30, "8M"),
    "ac": (30, "8M"),
    "balanced": (30, "4M"),
    # 30 fps in Battery saver (owner, 2026-12-11: "on battery saver cap app
    # stream to 30fps"; was 15, then 25 the same day), the same as Wi-Fi in
    # the other modes; only the cable's 60 stays above it. 2 Mbit/s as before.
    "saving": (30, "2M"),
}
PHONE_DP = (360, 640)
# The fewest pixels a point a phone display is drawn at (the quality menu's
# lowest step on a 1x screen): 80 dpi.
MIN_DRAW = 0.5
TITLE_ROOM = 90            # title bar, taskbar and a margin, in screen points


def display_size(scale=1.0, room=None, phone_dp=None):
    """--new-display's WIDTHxHEIGHT/DPI: the phone's own screen in dp
    (PHONE_DP: its shape, e.g. 411 x 914 for a 9:20 phone, so apps lay out
    as on the phone; owner, 2026-12-08: 360 x 640 made everything look big),
    as tall as ROOM (the screen's free height, in points) allows: one dp is
    at most one point. Shown pixel for pixel at SCALE. Sizes are multiples
    of 8 (video encoders want that)."""
    scale = min(max(float(scale or 1.0), MIN_DRAW), 4.0)
    w_dp, h_dp = phone_dp or PHONE_DP
    k = 1.0                                   # points per dp
    if room:
        k = min(1.0, max(0.6, (float(room) - TITLE_ROOM) / h_dp))

    def px(dp):
        return max(8, int(round(dp * k * scale / 8.0)) * 8)
    return "%dx%d/%d" % (px(w_dp), px(h_dp), round(160 * k * scale))


def pixels(size, window=None):
    """The picture's (width, height) in pixels: WINDOW, else SIZE's
    "WxH/dpi"; None when neither says."""
    if window:
        return tuple(window)
    return tuple(int(x) for x in size.split("/")[0].split("x")) if size else None


def phone_screen_dp(screen):
    """(w px, h px, dpi) -> the phone's screen in dp (w, h)."""
    w, h, d = screen
    return int(round(w * 160.0 / d)), int(round(h * 160.0 / d))


def new_display(screen=None, scale=1.0, room=None, follow=True):
    """(--new-display value, (window width, height) in pixels or None) for
    an app window. Each app is one of two ways (owner, 2026-12-08: a switch
    on the window's title bar, remembered per app, FIT_FILE):

    FOLLOW (the default): the display is the window, and follows it when it
    is resized (--flex-display, None for the window), at KiteOS's own size:
    one dp a point (follow_display, in the screen's own pixels: 200 dpi at
    125 %), the phone's width in dp, as tall as the screen allows. Shrinking the phone's whole tall shape to fit made
    everything 15 % smaller than KiteOS's own text (owner, 2026-12-08: "why
    it looks so small"); a following display need not be the phone's shape.
    Apps that size things by the phone's main screen come out too big this
    way: those are kept at

    the phone's own size: with the phone's own screen (w px, h px, dpi) the virtual display is that
    screen exactly, so every app agrees on its size: some (TikTok) take their
    sizes from the phone's main screen whatever display they draw on, and a
    display of another density made them 2 to 2.5 times too big (owner,
    2026-12-08). The video is scaled to the window (--max-size, display_size's
    pixels for that shape) before it is sent, so Wi-Fi carries no more than
    before; the display keeps its size (no --flex-display: it would make the
    display the window's size at the phone's density, too small, and with it
    --max-size made the display square).
    Without it, display_size's own display, resized with the window."""
    if not screen:
        return display_size(scale, room), None
    w, h, d = screen
    window = display_size(scale, room, phone_screen_dp(screen)).split("/")[0]
    ww, wh = (int(x) for x in window.split("x"))
    if follow:
        return follow_display(scale, room, phone_screen_dp(screen)), None
    return "%dx%d/%d" % (w, h, d), (ww, wh)


def follow_display(scale=1.0, room=None, phone_dp=None):
    """A following display's WIDTHxHEIGHT/DPI: one dp a point at SCALE
    (KiteOS's own size), the phone's width in dp, its height or what the
    screen's free height ROOM allows (not under 320 dp), multiples of 8."""
    scale = min(max(float(scale or 1.0), MIN_DRAW), 4.0)
    w_dp, h_dp = phone_dp or PHONE_DP
    if room:
        h_dp = min(h_dp, max(320, int(float(room) - TITLE_ROOM)))

    def px(dp):
        return max(8, int(round(dp * scale / 8.0)) * 8)
    return "%dx%d/%d" % (px(w_dp), px(h_dp), round(160 * scale))


# The apps kept at the phone's own size (new_display), one package name a
# line; every other app follows its window. kite-decor reads it too, to draw
# the title bar's switch (kite-phone-back.hpp).
def fit_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "kite", "phone-fit")


def kept_phone_size(path=None):
    try:
        with open(path or fit_path(), encoding="utf-8") as f:
            return {line.strip() for line in f if registry.valid_package(line.strip())}
    except OSError:
        return set()


def keep_phone_size(package, keep, path=None):
    """Remember PACKAGE at the phone's size (KEEP) or following its window."""
    path = path or fit_path()
    kept = kept_phone_size(path)
    (kept.add if keep else kept.discard)(package)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("".join(p + "\n" for p in sorted(kept)))
    os.replace(tmp, path)


def parse_phone_screen(text):
    """`wm size; wm density` -> the phone's screen (w px, h px, dpi), portrait, or None.
    An override (Display size in its settings) counts over the physical."""
    def last(label):
        found = re.findall(r"(?:Override|Physical) %s: (\S+)" % label, text or "")
        over = re.findall(r"Override %s: (\S+)" % label, text or "")
        return (over or found or [None])[-1]
    size, density = last("size"), last("density")
    try:
        w, h = (int(x) for x in size.split("x"))
        d = int(density)
    except (AttributeError, ValueError):
        return None
    if d <= 0:
        return None
    w, h = sorted((w, h))                     # portrait
    return w, h, d


def window_points(scale=1.0, room=None, phone_dp=None, follow=False):
    """The app window's size in points: the phone display (display_size, or
    follow_display for an app that follows its window) shown pixel for
    pixel on a screen of SCALE (scrcpy sizes its window in pixels on
    Wayland, SDL_VIDEO_WAYLAND_SCALE_TO_DISPLAY)."""
    size = (follow_display if follow else display_size)(scale, room, phone_dp).split("/")[0]
    w, h = (int(x) for x in size.split("x"))
    scale = min(max(float(scale or 1.0), 1.0), 4.0)
    return int(round(w / scale)), int(round(h / scale))


def parse_outputs(text):
    """`wlr-randr --json` -> (largest scale, smallest height in points) of
    the screens that are on, or (1.0, None)."""
    try:
        outs = json.loads(text)
    except ValueError:
        return 1.0, None
    scale, room = 1.0, None
    for o in outs if isinstance(outs, list) else []:
        if not isinstance(o, dict) or not o.get("enabled"):
            continue
        s = float(o.get("scale") or 1.0)
        scale = max(scale, s)
        mode = next((m for m in o.get("modes", []) if m.get("current")), None)
        if mode and mode.get("height"):
            h = mode["height"] / s
            if o.get("transform") in ("90", "270", "flipped-90", "flipped-270"):
                h = mode["width"] / s
            room = h if room is None else min(room, h)
    return scale, room


def screen():
    try:
        p = subprocess.run(["wlr-randr", "--json"], capture_output=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return 1.0, None
    return parse_outputs(p.stdout.decode("utf-8", "replace")) if p.returncode == 0 else (1.0, None)
# A launch that ends this soon with an error is tried once more, with the app
# stopped first ("+package"): a virtual display that came up empty (the app
# was already running on the phone's own screen) is the usual cause.
QUICK_FAIL = 8.0


def power_mode(path=None):
    try:
        with open(path or POWER_FILE, encoding="utf-8") as f:
            mode = f.read().strip()
    except OSError:
        return "balanced"
    return mode if mode in PROFILES else "balanced"


def app_id(phone_id, package):
    return "phone.%s.%s" % (phone_id, package)


# A cable is steady and roomy (owner, 2026-12-08: "maximize the quality"):
# 60 fps, 16 Mbit/s video, 256 kbit/s audio, outside Battery saver.
CABLE_FPS, CABLE_RATE, CABLE_AUDIO = 60, "16M", "256K"

# Settings' "Maximum frame rate" (owner, 2026-12-16); 0 is Automatic. 60 is
# what Android draws a display made for another screen at.
FPS_STEPS = (60, 45, 30, 20, 15)
FPS_CHOICES = (0,) + FPS_STEPS


def bit_rate(mode, how="wifi", link_mbps=None, quality=None, host=None):
    """scrcpy's --video-bit-rate for the connection: a cable the cable's
    16 Mbit/s; Wi-Fi as before 2.1.9 (owner, 2026-12-09: "better for app
    streaming via Wi-Fi capped as before"): a tenth of the slower Wi-Fi leg's
    sending speed (the phone's, or the laptop's own, HOST: slower_link), 2 to
    6 Mbit/s (4 when neither is known), HOST_24GHZ_MOST_MBPS at most while
    the laptop is on 2.4 GHz, never more than the power mode's, 2 less when
    the link jitters over 100 ms or loses packets; Battery saver 2 at most
    either way."""
    if mode == "saving":
        return PROFILES["saving"][1]
    if how == "cable":
        return CABLE_RATE
    link_mbps = slower_link(link_mbps, host)
    most = int(PROFILES.get(mode, PROFILES["balanced"])[1].rstrip("M"))
    rate = min(most, 4 if not link_mbps else min(WIFI_MOST_MBPS, max(2, int(link_mbps) // 10)))
    if on_24ghz(host):
        rate = min(rate, HOST_24GHZ_MOST_MBPS)
    if wifi_shaky(quality):
        rate = max(2, rate - 2)
    return "%dM" % rate


WIFI_MOST_MBPS = 6      # Wi-Fi's most, whatever the link (the cable's is 16)

# The laptop's own Wi-Fi leg (owner, 2026-12-12). The phone's sending speed
# was the only link speed known, but the laptop's own Wi-Fi can be the slow
# part: on the Fujitsu (an AX201 that cannot see the building's 5 GHz
# network, channel 36) the phone sent at 259 Mbit/s on 5 GHz while the
# laptop sat on a crowded 2.4 GHz channel, and a 6 Mbit/s stream queued
# there (pings 8 to 437 ms while streaming). Read with `iw` (kite-shell
# depends on it) whenever the link is measured, no timer; a laptop whose
# route goes over a cable is not the slow part and is not asked.
HOST_24GHZ_MOST_MBPS = 3    # owner, 2026-12-12: half of Wi-Fi's 6 while the laptop is on 2.4 GHz
IW = "/usr/sbin/iw"
ROUTE_FILE = "/proc/net/route"


def parse_iw_link(text):
    """`iw dev IFACE link` -> {"freq": MHz, "tx_mbps": Mbit/s or None}, or
    None when it is not connected."""
    freq = re.search(r"^\s*freq:\s*([\d.]+)", text or "", re.M)
    if not freq:
        return None
    tx = re.search(r"^\s*tx bitrate:\s*([\d.]+)\s*MBit/s", text or "", re.M)
    return {"freq": float(freq.group(1)), "tx_mbps": float(tx.group(1)) if tx else None}


def default_route_iface(route_text):
    """/proc/net/route -> the interface of the default route (the lowest
    metric), or None."""
    best = None
    for line in (route_text or "").splitlines()[1:]:
        f = line.split()
        if len(f) >= 7 and f[1] == "00000000":
            try:
                metric = int(f[6])
            except ValueError:
                continue
            if best is None or metric < best[0]:
                best = (metric, f[0])
    return best[1] if best else None


def host_wifi(route_text=None, sys_net="/sys/class/net", run=None):
    """The laptop's own Wi-Fi link when its default route goes over Wi-Fi:
    {"freq", "tx_mbps", "iface"}; None over a cable, without a route, or
    when iw says nothing."""
    if route_text is None:
        try:
            with open(ROUTE_FILE, encoding="utf-8") as f:
                route_text = f.read()
        except OSError:
            return None
    iface = default_route_iface(route_text)
    if not iface or not os.path.isdir(os.path.join(sys_net, iface, "wireless")):
        return None
    text = (run or _run_iw)([IW, "dev", iface, "link"])
    link = parse_iw_link(text)
    if link:
        link["iface"] = iface
    return link


def _run_iw(argv):
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout if p.returncode == 0 else None


def slower_link(link_mbps=None, host=None):
    """The slower of the phone's sending speed and the laptop's own (HOST),
    in Mbit/s, of those known; None when neither is."""
    known = [x for x in (link_mbps, (host or {}).get("tx_mbps")) if x]
    return min(known) if known else None


def on_24ghz(host=None):
    """Whether the laptop's own Wi-Fi (HOST) is on the 2.4 GHz band."""
    freq = (host or {}).get("freq")
    return bool(freq) and freq < 3000


def wifi_poor(link_mbps=None, quality=None):
    """A poor Wi-Fi link: under 20 Mbit/s, or 5 % of the pings lost."""
    return (link_mbps is not None and link_mbps < 20) or (quality or {}).get("loss", 0.0) >= 5


def wifi_shaky(quality=None):
    """A link that jitters over 100 ms or loses packets (2 % or more)."""
    q = quality or {}
    return (q.get("jitter") is not None and q["jitter"] > 100) or q.get("loss", 0.0) >= 2


def parse_encoders(text):
    """`scrcpy --list-encoders` -> the codecs the phone encodes in hardware."""
    return {m.group(1) for m in re.finditer(r"--video-codec=(\w+)\s+--video-encoder=\S+\s+\(hw\)", text or "")}


def best_codec(hardware):
    """H.265 where the phone encodes it in hardware: about the same picture
    in a third less data, which a busy Wi-Fi link needs (owner, 2026-12-08);
    else H.264, which every phone has."""
    return "h265" if "h265" in (hardware or set()) else "h264"


# Over Wi-Fi frames arrive unevenly (the Infinix on 2.4 GHz: ping jitter about
# 70 ms): held this long before they are shown, they are shown evenly, at
# the cost of as much delay (scrcpy's audio buffer is 50 ms too, so sound
# stays in step). A cable is steady: no buffer.
WIFI_VIDEO_BUFFER_MS = 50


def video_buffer(how="wifi"):
    return WIFI_VIDEO_BUFFER_MS if how == "wifi" else 0


def english():
    """The surroundings of a program whose words are read here."""
    return dict(os.environ, LC_ALL="C.UTF-8")


def parse_ping(text):
    """`ping -c N -i 0.2 ADDR` -> {"rtt", "jitter", "loss", "rtts"} (ms, ms,
    per cent, each reply's round trip in ms: empty with ping -q), or None."""
    loss = re.search(r"([\d.]+)% packet loss", text or "")
    rtt = re.search(r"= [\d.]+/([\d.]+)/[\d.]+/([\d.]+) ms", text or "")
    if not loss or not rtt:
        return None
    return {"rtt": float(rtt.group(1)), "jitter": float(rtt.group(2)), "loss": float(loss.group(1)),
            "rtts": [float(t) for t in re.findall(r"time=([\d.]+) ms", text)]}


# The video buffer from what the link did lately, not from one ping (owner,
# 2026-12-11). Measured on the Fujitsu: a window opened while six pings
# spread under 10 ms got no buffer, then frames came 80 to 300 ms late (p90)
# for the rest of the stream. Every measurement (one at connect, one before
# each window, one a minute while windows stream) is kept LINK_MEMORY s, and
# the buffer is how late the slow round trips of all of them came: the 90th
# percentile less the best (link_spread). For the next windows; a window
# that is open keeps its buffer (scrcpy cannot change it, and a restart
# would start the app again).
LINK_MEMORY = 300
WIFI_VIDEO_BUFFER_MOST = 250    # ms (owner, 2026-12-11; was 150): scrolling feels this much late at worst


def link_spread(rtts):
    """Round trips in ms -> how much later than the best the slow ones came
    (the 90th percentile less the fastest), or None under three replies."""
    if len(rtts) < 3:
        return None
    s = sorted(rtts)
    return s[int(round(0.9 * (len(s) - 1)))] - s[0]


def pooled_quality(history, now, memory=LINK_MEMORY):
    """[(monotonic time, parse_ping's dict)] -> the latest measurement, with
    "spread" (link_spread) over every reply of those within MEMORY s, or None."""
    recent = [(t, q) for t, q in history if now - t <= memory and q]
    if not recent:
        return None
    q = dict(recent[-1][1])
    q["spread"] = link_spread([r for _t, x in recent for r in x.get("rtts") or []])
    return q


AUDIO_BUFFER_MIN = 50   # scrcpy's own default: what Opus needs to play without gaps


def audio_settings(how="wifi", link_mbps=None, quality=None, video_buffer_ms=0, mode="balanced"):
    """(audio bit rate, audio buffer ms) for the connection: Opus at the
    cable's 256 kbit/s on a cable, 128 on Wi-Fi, 64 on a poor link or in
    Battery saver (it still sounds clean); the buffer never under
    AUDIO_BUFFER_MIN and as long as the video buffer when that is longer, so
    sound and picture stay together."""
    if mode == "saving":
        rate = "64K"
    elif how != "wifi":
        rate = CABLE_AUDIO
    else:
        rate = "64K" if wifi_poor(link_mbps, quality) else "128K"
    return rate, max(AUDIO_BUFFER_MIN, int(video_buffer_ms or 0))


def stream_profile(mode, how="wifi", link_mbps=None, quality=None, host=None, max_fps=0):
    """(fps, bit rate, video buffer ms) for the connection as measured:
      - a cable: 60 fps, 16 Mbit/s, no buffer (it is steady);
      - Wi-Fi as before 2.1.9 (owner, 2026-12-09): the power mode's 30 fps,
        20 on a poor link (wifi_poor, the slower leg: slower_link); the rate
        from bit_rate (2 to 6 Mbit/s, 3 with the laptop on 2.4 GHz);
        a buffer as long as the slow round trips of the last minutes came
        late (pooled_quality's spread; ping's jitter without it): none on a
        clean link, at most WIFI_VIDEO_BUFFER_MOST, 50 when not measured yet;
      - Battery saver keeps its 30 fps and 2 Mbit/s either way.
    QUALITY: parse_ping's numbers, or None when not measured. HOST: the
    laptop's own Wi-Fi (host_wifi), or None. MAX_FPS (one of FPS_STEPS) is the
    frame rate whatever the mode and the link (owner, 2026-12-16: "battery
    saver, poor link and wifi fps only apply when I choose automatic"); the
    bit rate and the buffer stay the connection's."""
    rate = bit_rate(mode, how, link_mbps, quality, host)
    link_mbps = slower_link(link_mbps, host)
    if mode == "saving":
        fps = PROFILES["saving"][0]
    elif how != "wifi":
        fps = CABLE_FPS
    else:
        fps = PROFILES.get(mode, PROFILES["balanced"])[0]
        if wifi_poor(link_mbps, quality):
            fps = min(fps, 20)
    fps = max_fps or fps
    if how != "wifi":
        return fps, rate, 0
    q = quality or {}
    late = q.get("spread") if q.get("spread") is not None else q.get("jitter")
    if late is None:
        buffer_ms = WIFI_VIDEO_BUFFER_MS
    else:
        buffer_ms = 0 if late < 10 else min(WIFI_VIDEO_BUFFER_MOST, int(round(late / 10.0)) * 10)
    return fps, rate, buffer_ms


# The phone's video encoder, for a steady stream over a jittery link (owner,
# 2026-12-08: "best experience"; the Infinix's MediaTek H.265 and H.264 take
# them): real-time priority; a key frame (the large ones) every 60 s instead
# of scrcpy's 10, as over adb's TCP nothing is lost that one would repair,
# and each was a burst a busy 2.4 GHz link stuttered on; no frame held back
# inside the encoder. A phone whose encoder refuses them gets the window
# again without them (kite-phoned, on_session_end).
ENCODER_OPTIONS = "priority:int=0,i-frame-interval:int=60,latency:int=1"


def scrcpy_args(serial, package, label, mode="balanced", audio=True, restart=False, size=None, window=None,
                screen_off=False, rate=None, codec="h264", buffer_ms=0, fps=None,
                audio_rate="128K", audio_buffer_ms=AUDIO_BUFFER_MIN, encoder_options=True):
    mode_fps, most = PROFILES.get(mode, PROFILES["balanced"])
    fps = fps or mode_fps               # stream_profile's, Battery saver's 30 in it
    rate = rate or most
    size = size or display_size()
    start = ("+" if restart else "") + package
    args = [
        "--serial=" + serial,
        "--new-display=" + size,
    ] + (["--max-size=%d" % max(window)] if window else ["--flex-display"]) + [
        "--no-vd-system-decorations",
        # Typing: letters go to the phone as text, other keys (Enter, arrows,
        # Ctrl+C) as key events. Text is what KiteOS's on-screen keyboard
        # sends, so this works with it as well as with a real keyboard (the
        # "uhid" physical-keyboard mode only passes key positions and drops
        # the on-screen keyboard's text). The phone's own on-screen keyboard is
        # hidden: the laptop's keyboard, or KiteOS's, does the typing.
        "--keyboard=sdk",
        "--prefer-text",
        "--display-ime-policy=hide",
        "--start-app=" + start,
        # the app's name only: scrcpy cannot change a title later, so a
        # connection figure there would soon be stale (owner, 2026-12-08)
        "--window-title=" + (registry.clean_text(label) or package),
        "--max-fps=%d" % fps,
        "--video-codec=" + (codec if codec in ("h264", "h265") else "h264"),
        "--video-buffer=%d" % max(0, int(buffer_ms or 0)),
        "--video-bit-rate=" + rate,
        "--no-terminal-title",
        # the frame rate shown, once a second, for the link's figures (fps_of)
        "--print-fps",
    ] + (["--video-codec-options=" + ENCODER_OPTIONS] if encoder_options else [])
    if not audio:
        args.append("--no-audio")
    else:
        args += ["--audio-bit-rate=" + audio_rate,
                 "--audio-buffer=%d" % max(AUDIO_BUFFER_MIN, int(audio_buffer_ms or 0))]
    if screen_off:
        # The phone's own screen goes dark while its apps show here; the
        # phone stays awake (the companion's keep-awake screen, which this
        # turns dark with everything else on the phone's own screen).
        args.append("--turn-screen-off")
    return args


# Settings, in ~/.config/kite/phone.json. screen_off: the phone's own screen
# is dark while its apps are open here. sound: the phone's sound plays here.
# prefer_cable: a plugged-in cable carries the connection (off: stay on Wi-Fi
# with the cable in, e.g. while it only charges).
# link: Phone in Quick settings (off: no connection at all); notifications,
# clipboard: shared with the phone (companion 1.0.27+); vibrate: a ringing
# phone vibrates while connected (owner, 2026-12-08)
DEFAULTS = {"screen_off": False, "sound": True, "prefer_cable": True, "link": True,
            "notifications": True, "clipboard": True, "vibrate": True,
            # the paired phone in use (owner, 2026-12-08: several phones, one
            # connected at a time); "" or one no longer paired: the first
            "active": "",
            # the picture quality an app window opens at, per cent (owner,
            # 2026-12-15: "set default picture quality for app streaming");
            # 0: automatic (default_quality)
            "quality": 0,
            # the most frames a second a window streams (owner, 2026-12-16: "I
            # also want to set maximum fps"); 0: automatic (stream_profile)
            "max_fps": 0}


def number_choices(name):
    """The values a setting that is a number may have, or None for another."""
    return {"quality": QUALITY_CHOICES, "max_fps": FPS_CHOICES}.get(name)


def parse_wlan_ip(text):
    """`ip -f inet addr show wlan0` -> the phone's Wi-Fi address, or None."""
    m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)/", text or "")
    return m.group(1) if m else None


def settings_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "kite", "phone.json")


def load_settings(path=None):
    out = dict(DEFAULTS)
    try:
        with open(path or settings_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return out
    if isinstance(data, dict):
        for k, v in DEFAULTS.items():
            if isinstance(data.get(k), type(v)) and isinstance(data.get(k), bool) == isinstance(v, bool):
                out[k] = data[k]
    for k in ("quality", "max_fps"):
        if out[k] not in number_choices(k):
            out[k] = 0
    return out


def save_settings(values, path=None):
    out = load_settings(path)
    for k, v in values.items():
        if number_choices(k) and v not in number_choices(k):
            continue                    # not a step: the one saved stays
        if k in DEFAULTS and isinstance(v, type(DEFAULTS[k])) and isinstance(v, bool) == isinstance(DEFAULTS[k], bool):
            out[k] = v
    registry.save_json(path or settings_path(), out)
    return out


# The phone's user state: RUNNING_LOCKED after a restart until the first
# unlock (no ordinary app runs then), RUNNING_UNLOCKED after.
USER_STATE_COMMAND = "am get-started-user-state $(am get-current-user)"


# Graphics drivers whose buffer sharing breaks scrcpy's window: on VMware's
# vmwgfx, Wayfire refuses the window's buffers ("importing the supplied
# dmabufs failed") and closes it; drawing with Mesa's software OpenGL works
# (tried 2026-12-07). Real graphics chips are left alone.
SOFTWARE_GL_DRIVERS = {"vmwgfx"}
SYS = os.environ.get("KITE_SYS", "/sys")


def gpu_drivers(sys_root=None):
    """The kernel drivers of the computer's graphics devices (/sys/class/drm)."""
    folder = os.path.join(sys_root or SYS, "class", "drm")
    out = set()
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for name in names:
        if re.fullmatch(r"card\d+", name):
            link = os.path.join(folder, name, "device", "driver")
            if os.path.islink(link):
                out.add(os.path.basename(os.readlink(link)))
    return out


def scrcpy_env(base, phone_id, package, adb_path, server_path=None, drivers=None):
    env = adbmod.own_server(base)
    if (gpu_drivers() if drivers is None else drivers) & SOFTWARE_GL_DRIVERS:
        env["LIBGL_ALWAYS_SOFTWARE"] = "1"
    env["SDL_APP_ID"] = app_id(phone_id, package)
    # On a scaled screen (125 %) SDL took the display's pixels for points and
    # the compositor stretched the picture: phone apps looked zoomed in and
    # soft (owner, 2026-12-08). Sized in real pixels instead, a 360 dp phone
    # display is 360 points wide, as sharp as the phone sends it.
    # (Tried for apps that follow their window, 2026-12-08: sized in points,
    # one pixel a point at 160 dpi, a third fewer pixels; the owner went back
    # to the laptop's own pixels.)
    env["SDL_VIDEO_WAYLAND_SCALE_TO_DISPLAY"] = "1"
    env["ADB"] = adb_path
    if server_path:
        env["SCRCPY_SERVER_PATH"] = server_path
    if env.get("WAYLAND_DISPLAY"):
        env["SDL_VIDEO_DRIVER"] = "wayland"
    return env


def desktop_entry(phone_id, package, label, phone_name, icon=None):
    """The .desktop text for one phone app. Exec opens it through phonectl,
    so Start and taskbar pins work after a restart too. Start puts it in a
    section of its own, "Apps on <phone>" (the X-KiteOS-Phone keys), not in
    All apps. TryExec hides it everywhere once KiteOS Phone is taken off."""
    label = registry.clean_text(label) or package
    phone_name = registry.clean_text(phone_name) or "Phone"
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Name=%s" % label,
        "Comment=%s on %s" % (label, phone_name),
        "TryExec=phonectl",
        "Exec=phonectl launch %s %s" % (phone_id, package),
        "Icon=%s" % (icon or "phone"),
        "StartupWMClass=%s" % app_id(phone_id, package),
        "Categories=X-KiteOS-Phone;",
        "Terminal=false",
        "X-KiteOS-Phone=%s" % phone_id,
        "X-KiteOS-Phone-Name=%s" % phone_name,
        "",
    ]
    return "\n".join(lines)


# The shell's notification list as it saves it (kite-shell 2.1.45+,
# kiteshell/notify.py save_list): {"version": 1, "notes": [records, newest
# first]}. The Phone app reads it for its badges (owner, 2026-12-15).
def note_list_path():
    state = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(state, "kite", "notification-list.json")


def read_note_list(path=None):
    """The list's records, or [] when there is none or it cannot be read."""
    try:
        with open(path or note_list_path()) as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return []
    notes = doc.get("notes") if isinstance(doc, dict) else None
    return [r for r in notes if isinstance(r, dict)] if isinstance(notes, list) else []


def note_counts(records, phone_id):
    """{package: how many of the phone's notifications from it are in the
    list}. A phone notification names its app by its launcher's id
    (desktop-entry phone.<phone id>.<package>). One that was read (opened, or
    marked as read) stays in the list but is not counted."""
    prefix = ("phone.%s." % phone_id).lower()
    counts = {}
    for rec in records:
        if rec.get("read") is True:
            continue
        entry = str(rec.get("desktop_entry") or "").strip()
        if entry.lower().endswith(".desktop"):
            entry = entry[:-len(".desktop")]
        if entry.lower().startswith(prefix):
            package = entry[len(prefix):]
            if package:
                counts[package] = counts.get(package, 0) + 1
    return counts


def badge_text(count):
    """A tile's badge: "" for none, "1".."9", "9+" (as the shell's bell)."""
    return "" if count <= 0 else ("9+" if count > 9 else str(count))


def desktop_path(phone_id, package):
    return os.path.join(registry.apps_dir(), app_id(phone_id, package) + ".desktop")


def write_desktop(phone_id, package, label, phone_name):
    return _write_desktop(phone_id, package, label, phone_name)[0]


def _write_desktop(phone_id, package, label, phone_name):
    """-> (path, whether the file was written)."""
    if not (registry.valid_id(phone_id) and registry.valid_package(package)):
        raise ValueError("bad phone or package name")
    icon = os.path.join(registry.icons_dir(phone_id), package + ".png")
    text = desktop_entry(phone_id, package, label, phone_name, icon if os.path.isfile(icon) else None)
    path = desktop_path(phone_id, package)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return path, False
    except OSError:
        pass
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)
    return path, True


def sync_launchers(phone_id, apps, phone_name):
    """A launcher for every app on the phone (Start lists them all, as macOS
    lists iPhone apps), and none for an app that is gone from it. Only
    files that change are written, so Start re-reads little. With no apps
    every launcher of the phone goes (the phone is away: Start shows a
    phone's apps only while it is connected). -> (written, removed) counts."""
    if not registry.valid_id(phone_id):
        raise ValueError("bad phone name")
    want = {a["package"]: a for a in apps if registry.valid_package(a.get("package"))}
    written = removed = 0
    for pkg, a in want.items():
        if _write_desktop(phone_id, pkg, a.get("label") or pkg, phone_name)[1]:
            written += 1
    folder = registry.apps_dir()
    screen = os.path.join(folder, app_id(phone_id, SCREEN) + ".desktop")
    if want:                      # the phone's own screen, with its apps
        text = screen_entry(phone_id, phone_name)
        try:
            with open(screen, encoding="utf-8") as f:
                same = f.read() == text
        except OSError:
            same = False
        if not same:
            os.makedirs(folder, exist_ok=True)
            with open(screen + ".tmp", "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(screen + ".tmp", screen)
            written += 1
    prefix = "phone.%s." % phone_id
    if os.path.isdir(folder):
        for name in os.listdir(folder):
            if name.startswith(prefix) and name.endswith(".desktop") and name[len(prefix):-8] not in want \
                    and not (want and name[len(prefix):-8] == SCREEN):
                os.unlink(os.path.join(folder, name))
                removed += 1
    return written, removed


LIST_RE = re.compile(r"^\s*([-*])\s+(.*?)\s{2,}([A-Za-z][\w.]*)\s*$")


def parse_list_apps(text):
    """`scrcpy --list-apps`: " * Label   package" (system app) or " - Label   package"."""
    out = []
    for line in text.splitlines():
        m = LIST_RE.match(line)
        if m and registry.valid_package(m.group(3)):
            out.append({"package": m.group(3), "label": m.group(2).strip(), "system": m.group(1) == "*"})
    return out


ERROR_RE = re.compile(r"ERROR:\s*(.*)")


def failure_reason(log):
    """The words to show when a phone app would not open, from scrcpy's log."""
    low = log.lower()
    if "device" in low and ("not found" in low or "disconnected" in low or "offline" in low
                            or "could not find any adb device" in low):
        return "The phone is not connected."
    if "unauthorized" in low:
        return "The phone has not allowed this computer yet. Check the phone's screen."
    if "new-display" in low and ("not supported" in low or "android 10" in low):
        return "This phone cannot open apps in their own window (Android 10 or newer is needed)."
    if "start-app" in low and "android 11" in low:
        return "This phone cannot open apps from here (Android 11 or newer is needed)."
    errors = ERROR_RE.findall(log)
    if errors and errors[-1].startswith(ENCODE_ERROR):
        return "The phone could not send the picture."
    if errors:
        return registry.clean_text(errors[-1], 160)
    return "The app could not be opened."


# The phone's own screen in a window (owner, 2026-12-08: a click on the
# phone in the Phone app): its session's "package" (Session, app id
# phone.<phone>.screen; kite-decor shows no fit switch for it).
SCREEN = "screen"


def mirror_args(serial, label, mode="balanced", window=None, screen_off=False, rate=None, codec="h264",
                buffer_ms=0, fps=None, encoder_options=True, **_audio):
    """scrcpy for the phone's own screen, mirrored: the picture scaled to
    the window (--max-size, the window's long side in pixels), keys and
    typing as in the app windows, no sound (sound_args carries it)."""
    mode_fps, most = PROFILES.get(mode, PROFILES["balanced"])
    fps = fps or mode_fps               # stream_profile's, Battery saver's 30 in it
    args = ["--serial=" + serial]
    if window:
        args.append("--max-size=%d" % max(window))
    args += [
        "--keyboard=sdk",
        "--prefer-text",
        "--window-title=" + (registry.clean_text(label) or "Phone"),
        "--max-fps=%d" % fps,
        "--video-codec=" + (codec if codec in ("h264", "h265") else "h264"),
        "--video-buffer=%d" % max(0, int(buffer_ms or 0)),
        "--video-bit-rate=" + (rate or most),
        "--no-audio",
        "--no-terminal-title",
        "--print-fps",
    ] + (["--video-codec-options=" + ENCODER_OPTIONS] if encoder_options else [])
    if screen_off:
        args.append("--turn-screen-off")
    return args


def screen_entry(phone_id, phone_name):
    """Start's launcher for the phone's own screen, among its apps."""
    phone_name = registry.clean_text(phone_name) or "Phone"
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Name=Phone screen",
        "Comment=%s's own screen, here" % phone_name,
        "TryExec=phonectl",
        "Exec=phonectl screen %s" % phone_id,
        "Icon=phone",
        "StartupWMClass=%s" % app_id(phone_id, SCREEN),
        "Categories=X-KiteOS-Phone;",
        "Terminal=false",
        "X-KiteOS-Phone=%s" % phone_id,
        "X-KiteOS-Phone-Name=%s" % phone_name,
        "",
    ])


AUDIO_OUTPUT_BUFFER = 10      # ms, scrcpy --audio-output-buffer (its default is 5)


def sound_args(serial, audio_rate="128K", audio_buffer_ms=AUDIO_BUFFER_MIN):
    """The phone's sound on its own (owner, 2026-12-08: with two apps open,
    closing the one that carried the sound sent it back to the phone; then
    "a dedicated stream for sound only when the phone connects"): no
    picture, no window, no control, one per phone for as long as it is
    connected (kite-phoned), as a speaker would be. The windows carry no
    sound: two captures of the phone's sound would play it twice."""
    return ["--serial=" + serial, "--no-video", "--no-window", "--no-control",
            "--audio-bit-rate=" + audio_rate,
            "--audio-buffer=%d" % max(AUDIO_BUFFER_MIN, int(audio_buffer_ms or 0)),
            # scrcpy's playback buffer: 5 ms by default, which crackles when
            # the computer is busy a moment; 10 is scrcpy's own advice
            "--audio-output-buffer=%d" % AUDIO_OUTPUT_BUFFER,
            "--no-terminal-title"]


# A protected video (DRM) in a phone app's window (owner, 2026-12-08: stuck
# on a black TikTok video, no way to scroll on): Android marks the app's
# window SENSITIVE_FOR_PRIVACY and, on a display that is captured, also
# DROP_INPUT, so every touch, key and scroll from here is dropped. KiteOS
# then moves the app to the phone's own screen (no DROP_INPUT there: the
# phone's own touches work), and back once the window is no longer sensitive.
DROPPED_RE = re.compile(r"Dropping \w+ event targeting \S+ ([A-Za-z][\w.]*)/\S+ .*DROP_INPUT")
WINDOW_RE = re.compile(r"name=[0-9a-f]+ ([A-Za-z][\w.]*)/\S+, id=\d+, displayId=(\d+), inputConfig=([^,]*),"
                       r".*?ActivityRecord\{\S+ u\d+ \S+ t(\d+)\}")


def dropped_package(line):
    """A logcat line of InputDispatcher dropping input for a protected
    window -> that app's package, else None."""
    m = DROPPED_RE.search(line or "")
    return m.group(1) if m else None


def app_windows(text, package):
    """`dumpsys input` -> PACKAGE's windows: [{display, task, sensitive, drop}]."""
    out = []
    for m in WINDOW_RE.finditer(text or ""):
        if m.group(1) == package:
            config = m.group(3)
            out.append({"display": int(m.group(2)), "task": int(m.group(4)),
                        "sensitive": "SENSITIVE_FOR_PRIVACY" in config, "drop": "DROP_INPUT" in config})
    return out


def line_buffered(argv, which=None):
    """ARGV run by stdbuf -oL (coreutils), so scrcpy writes each line as it
    comes (its stdout into a pipe is otherwise buffered by the 4 KB)."""
    import shutil
    stdbuf = (which or shutil.which)("stdbuf")
    return [stdbuf, "-oL"] + list(argv) if stdbuf else list(argv)


FPS_RE = re.compile(r"^INFO: (\d+) fps\b")

# While any window of a phone is open its screen timeout is at its longest
# (owner, 2026-12-11: "Never while windows open"). Each app's display has
# its own sleep timer on Android 14+, at the phone's screen timeout: a
# HOT 60 Pro+ at 30 s switched X's display off while it sat idle, its
# window went black, and nothing injected from the shell wakes it again
# (only reopening did). The phone's own value is kept on disk
# (held_timeout_file) and put back when the last window closes, or when the
# phone next connects after a crash or a dropped link.
HELD_SCREEN_TIMEOUT = 2147483647        # ms: Android's "never"


def held_timeout_file(phone_id):
    return os.path.join(registry.state_dir(), phone_id, "screen-timeout")


def parse_timeout(text):
    """`settings get system screen_off_timeout` -> ms, or None."""
    text = (text or "").strip()
    return int(text) if text.isdigit() and int(text) > 0 else None


# KiteOS Phone's own window (kitephone/client, SMOOTHER-STREAMING.md §4):
# the picture decoded on the graphics chip, with scrcpy's options. Used
# wherever `kite-phone-window --check CODEC` says this computer can (a VA-API
# decoder and a Wayland screen); scrcpy everywhere else, and for a window
# that ends with NO_PICTURE (the picture could not be decoded or drawn).
# KITE_PHONE_WINDOW=scrcpy in the agent's environment keeps scrcpy.
OWN_WINDOW = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "kite-phone-window")
OWN_WINDOW_NO_PICTURE = 75
# In its own window the phone draws at a share of the screen's pixels a
# point, and the graphics chip scales the picture up (owner, 2026-12-11: "put
# back 80% laptop resolution render"; as KiteOS Phone for macOS, which draws
# at 70 %). The share is the window's picture quality, chosen from the title
# bar's quality button (owner, 2026-12-12: "reduce the quality by percent
# manually"), for that window only: each window opens at DEFAULT_QUALITY
# again. The layout stays (the same dp, fewer pixels at a lower dpi); the
# frame rate and bit rate are the connection's as before. scrcpy can follow a
# window only in the screen's pixels or in points, so its windows keep the
# screen's pixels and have no quality menu.
QUALITY_STEPS = (100, 90, 80, 70, 60, 50)
DEFAULT_QUALITY = 80
# Settings' "Picture quality" (owner, 2026-12-15): each window opens at the
# step chosen there instead; 0 is Automatic, as before
QUALITY_CHOICES = (0,) + QUALITY_STEPS
QUALITY_RE = re.compile(r"^QUALITY: (\d+)$")


def default_quality(scale=1.0, chosen=0):
    """A window's quality when it opens: CHOSEN (Settings' step), or when
    that is 0 (Automatic) DEFAULT_QUALITY, or the next step up that still
    draws one pixel a point (a 1x screen, the Chromebook: 100, as before
    2026-12-12)."""
    if chosen in QUALITY_STEPS:
        return chosen
    scale = min(max(float(scale or 1.0), 1.0), 4.0)
    for q in sorted(s for s in QUALITY_STEPS if s >= DEFAULT_QUALITY):
        if scale * q / 100.0 >= 1.0 - 1e-9:
            return q
    return 100


def own_draw_scale(scale=1.0, quality=None):
    """The pixels a point an own window's phone display is made at: QUALITY
    per cent of the screen's (default_quality when not given), never under
    MIN_DRAW."""
    scale = min(max(float(scale or 1.0), 1.0), 4.0)
    q = default_quality(scale) if quality is None else quality
    return max(MIN_DRAW, scale * q / 100.0)


def quality_of(line):
    """The own window's answer from its quality menu ("QUALITY: 60") -> 60;
    None for any other line or a share that is not a step."""
    m = QUALITY_RE.match((line or "").strip())
    q = int(m.group(1)) if m else None
    return q if q in QUALITY_STEPS else None


# The size in pixels an own window now asks the phone for ("SIZE: 2744x1616"),
# for the agent when the phone's encoder fails at it (Agent.smaller).
SIZE_RE = re.compile(r"^SIZE: (\d{1,5})x(\d{1,5})$")
# scrcpy's server when the phone's encoder stopped; it tries twice more, then ends
ENCODE_ERROR = "Capture/encoding error"


def size_of(line):
    """An own window's "SIZE: WxH" -> (w, h), else None."""
    m = SIZE_RE.match((line or "").strip())
    return (int(m.group(1)), int(m.group(2))) if m else None


def own_window_works(codec, env=None, run=None):
    """True when kite-phone-window can show CODEC on this computer."""
    env = os.environ if env is None else env
    if env.get("KITE_PHONE_WINDOW") == "scrcpy" or not os.access(OWN_WINDOW, os.X_OK):
        return False
    try:
        p = (run or subprocess.run)([OWN_WINDOW, "--check", codec], capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return p.returncode == 0


def fps_of(line):
    """scrcpy --print-fps's line ("INFO: 30 fps", "INFO: 58 fps (+2 frames
    skipped)") -> the frames shown in the last second, else None."""
    m = FPS_RE.match((line or "").strip())
    return int(m.group(1)) if m else None


def close_task_command(package, even_in_use=False):
    """The shell line that takes PACKAGE's tasks off the phone once its
    window here is closed (owner, 2026-12-08: "make sure the app also closes
    on the phone"). scrcpy ends the app on its own display, but Android
    keeps the task in the phone's recent apps; `am stack remove` takes it
    away. Not while the phone's own screen shows that app (it is in use
    there), unless EVEN_IN_USE (it is there only because KiteOS handed it
    over for a protected video). PACKAGE must be registry.valid_package
    (letters, digits, dots)."""
    pat = package.replace(".", "\\.")
    keep = "" if even_in_use else (
        "top=$(dumpsys activity activities 2>/dev/null | grep -m1 topResumedActivity); "
        "case \"$top\" in *' %s/'*) exit 0;; esac; " % package)
    return (keep + "for t in $(dumpsys activity recents 2>/dev/null | "
            "sed -n 's/.*Task{[0-9a-f]* #\\([0-9]*\\) .*[AI]=[0-9]*:%s[ }].*/\\1/p'); "
            "do am stack remove $t; done" % pat)
