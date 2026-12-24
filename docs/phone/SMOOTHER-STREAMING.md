# KiteOS Phone: smoother app windows on the Chromebook and the Fujitsu

Written 2026-12-11 on the Mac, after the macOS edition of KiteOS Phone
([kite-phone-mac](https://github.com/iwankurnia/kite-phone-mac), v1.0.0) turned
out visibly smoother than KiteOS Phone on KiteOS with the same phone (Iwan's
Sense 10, Android 17) over the same Wi-Fi. Nothing here is built or tried yet.
Continue on the Fujitsu: measure first (§1), then work down the list, trying
each step on the device before committing (request → try on the device →
owner's OK → commit, push, release).

## Why the Mac is smoother

1. **Decoding (the main reason).** KiteOS runs the stock `scrcpy` program,
   which decodes H.264/H.265 in software with FFmpeg (scrcpy has no hardware
   decoding). Every frame of every window is decoded by the processor, copied
   to the GPU through SDL, drawn, then composited again by Wayfire. The Mac
   edition has its own client: the compressed frames go straight to an
   `AVSampleBufferDisplayLayer`, decoded by the M2's media engine
   (VideoToolbox) and scaled on the GPU; no decoded picture passes the
   processor.
2. **The machines.** A low-power Celeron (Chromebook) decoding video in
   software runs near its limit, so any other work shows as uneven frames. The
   Fujitsu (10th-gen Core, AX201 Wi-Fi) has more room but pays the same way.
3. **Frame pacing.** The Mac shows each frame at once (`DisplayImmediately`)
   at the next refresh. On KiteOS a frame passes SDL, Wayland and Wayfire,
   and each can hold it a refresh.
4. **Scrolling.** The Mac sends the trackpad's precise fractional deltas as
   fractional scroll steps, tuned with the owner: **64 points of finger travel
   = one wheel step** (Android scrolls 64 dp a step), **one axis per gesture**
   (the first 3 points decide; the rest and its glide stay on that axis),
   **40 % of the Mac's momentum** (none felt abrupt, all of it ran on).
   KiteOS turns the touchpad into SDL wheel clicks, or since kite-phone 1.2.10
   / plug-ins 0.5.20 a finger drag in phone windows.
5. **Not the reason:** the phone side is the same (encoder, scrcpy-server,
   30 fps / a few Mbit/s on Wi-Fi). The Mac asks the phone for 70 % of its
   pixels, but a 1× Chromebook screen already asks for fewer.

## Why the Mac's picture is clearer (not the bit rate)

The Mac uses KiteOS's bit-rate rules unchanged (`stream_settings`: a tenth of
the phone's Wi-Fi link speed, clamped 2–6M, 4M unknown, minus 2M on jitter;
16M on a cable). On 2026-12-11 every Mac window opened at 6M, H.264, 30 fps,
no buffer: KiteOS picks the same for that phone on that Wi-Fi. The clearer
picture comes from elsewhere:

- **Android draws at a higher dpi.** A Mac window asks for 224 dpi (Retina 2×
  × the 70 % share), so every dp has 1.4 pixels and text and icons get more
  detail. On a 1× screen KiteOS asks for 160 dpi: one pixel a dp.
- **The panel.** The MacBook Air is about 224 pixels per inch; the
  Chromebook 11's 1366×768 panel about 135.
- **The Mac's scaling.** The 552×1144 picture is scaled up to the window's
  physical pixels by Core Animation's high-quality filter, which softens
  compression blocks rather than showing them.
- **More bits per pixel.** At 6M the 70 % share gives each pixel about half
  again as many bits as a full-Retina request, so fast scrolling shows fewer
  compression artefacts.
- **Not the codec.** The Mac is on H.264 for this phone (its first H.265 try
  failed and it remembered H.264, KiteOS's fallback too); at the same bit
  rate H.265 should be a little sharper.

For KiteOS: on a scaled screen (Fujitsu at 125 % or more) Android already
draws above 160 dpi, so 2e (a smaller share) trades a little sharpness for
smoothness: measure both. On a 1× screen the only clarity lever is asking for
more dpi than the screen (for example 1.4× at 160 → 224 dpi, scaled down by
the GPU): sharper text, but more pixels to encode and decode, so only after
§4 moves decoding to the GPU.

## 1. Measure first (both laptops, about 10 minutes)

- `top` while scrolling a feed in one phone window: `scrcpy` at 80 % or more
  of a core = decoding is the limit.
- `intel_gpu_top` (package `intel-gpu-tools`; ask before installing): the
  video engine idle while the CPU is busy confirms it.
- `vainfo` (package `vainfo`): which codecs the iGPU decodes (Gemini/Jasper
  Lake and Comet/Ice Lake should list H.264 and HEVC).
- The taskbar's "N fps" while scrolling (from `--print-fps`): 30 is the
  target; under about 25 the decoder is falling behind.
- Write the numbers (per laptop, H.264 and H.265, one and three windows) into
  this file before changing anything.

### Measured on the Fujitsu, 2026-12-11 (the finding: it is the link, not decoding)

Set-up: Fujitsu FARQ27011 (i5-1145G7, Iris Xe, AX201), KiteOS 2.1.28,
kite-phone 1.2.11, on battery in **Battery saver**; Iwan's Sense 10 (SH-M33,
Android 17) over Wi-Fi; both on the building's `Residence4` 2.4 GHz access
point (laptop −50 dBm, 150 Mbit/s link; phone −43 dBm, 81 Mbit/s). One X
window, scrolled by script (`input -d <display> swipe` every 0.8 s), H.265.
Tools, kept for re-runs: [`tests/measure/phone-frames.py`](../../tests/measure/phone-frames.py)
(speaks scrcpy-server's protocol, times every frame before decoding: the
phone's own frame spacing, arrival spacing here, and the delay on the way)
and [`tests/measure/phone-cpu.py`](../../tests/measure/phone-cpu.py)
(processor per scrcpy thread, Wayfire, and the GL driver scrcpy loaded).

| Stage | Measured | Verdict |
|---|---|---|
| Phone encoder | a frame every 66.7 ms (p99 75 ms) at the asked 15 fps | steady: not the cause |
| Wi-Fi + adb (TCP) | delay over the best frame: p50 23–1190 ms, p90 40–2570 ms, worst 6.3 s; frames arrive in bursts (half 0 ms after the one before); 7–98 % of frames held up over 50 ms, changing minute to minute | **the cause** |
| Ping, each leg to the router | laptop 3 / 22 / 65 ms, phone 6 / 25 / 95 ms (min / avg / max); laptop ↔ phone 29 / 82 / 341 ms, one burst at 2.7 s avg | a congested 2.4 GHz channel, crossed twice |
| TCP | every stream (each window, sound, controls) shares **one** adb TCP connection; 1,524 packets out of order on it at the laptop (losses the phone resent) | one lost packet holds every frame behind it: 100–300 ms ping spikes become multi-second stalls |
| Laptop decoding | scrcpy 1–2 % of one core (488×968 and 1918×988 windows); Wayfire 4–5 % | not the cause on this laptop |
| Drawing | scrcpy holds `/dev/dri/renderD128` (Mesa Iris), no software GL | already on the GPU (2b done) |
| Laptop Wi-Fi power save | A/B, two rounds × three runs each way: no consistent difference (the worst round was with it **off**) | not the lever; 2c dropped |
| Power mode | Battery saver: 15 fps, 2 Mbit/s | halves the frame rate against the Mac's 30, by policy |
| Video buffer | chosen from one short ping when the window opens: jitter was < 10 ms then, so `--video-buffer=0`, while the link later ran 28–65 ms ping jitter and far larger frame delay | the buffer is off when it is needed |
| GPU decode available | `vainfo`: Iris Xe decodes H.264, HEVC Main and Main10; GStreamer `libgstva.so` (vah264dec/vah265dec) and `waylandsink` already installed | §4 needs few new packages; it saves battery, not smoothness, here |

What this changes:

- **Decoding is not why this laptop stutters**; on the Chromebook's Celeron
  it may still be (not measured yet). §4 stays a battery item.
- **The network path is.** The Mac's smoothness is most likely its network
  (to ask: was the Mac on `Residence3_5G` 5 GHz? The AX201 here is
  region-locked out of that network's channel) or a quieter moment; the Mac
  uses the same adb/TCP transport, so it has the same weakness on a bad link.
- Next tests, in order of expected gain:
  1. **One hop on 5 GHz:** the phone's hotspot on 5 GHz (the AX201 may use
     channels 149–161), the laptop joined to it, same probe. If the phone can
     keep `Residence4` while sharing (STA + AP), internet stays as it is.
  2. **Video buffer from the measured frame delay**, re-measured while
     streaming, not from one ping at open (p90 of the delay, capped).
  3. Battery saver's 15 fps: an owner's call (e.g. 30 fps while a window is
     in front and the link is clean).

### Done on 2026-12-11 (uncommitted tries, then committed; tuned on the Fujitsu)

- **Video buffer from the last five minutes of pings** (kite-phone): every
  round trip of each measure is kept for `LINK_MEMORY` 300 s, and while a
  window streams over Wi-Fi the link is measured again once a minute. The
  buffer of the **next** window opened is the 90th percentile of those round
  trips less the best (`link_spread`), to 10 ms, at most 250 ms
  (`WIFI_VIDEO_BUFFER_MOST`, owner's pick; was 150 from one ping's mdev). A
  window already open is never restarted (owner). Seen live: 40 to 70 ms on
  2.4 GHz, 0 to 20 ms once the phone moved to `Residence3_5G` 5 GHz (pings
  3/8/40 ms, frame delay p50 5 ms: the biggest gain measured).
- **Battery saver: 30 fps** (owner; was 15, briefly 25) at the same 2 Mbit/s.
- **Fewer pixels: tried and taken back.** 70 % in Battery saver (as the Mac),
  then 80 % in every mode, were built (stock scrcpy can only use points or
  the screen's pixels, so 1 pixel a point on a 125 % screen); the owner took
  it back the same day: phone windows stay in the screen's own pixels.
- **Measuring tools:** `tests/measure/phone-frames.py` (speaks
  scrcpy-server itself and times every frame: fps, Mbit/s, delay over best,
  gaps) and `tests/measure/phone-cpu.py` (per-thread CPU of scrcpy, Wayfire
  and the agent, and the GL driver scrcpy loaded).

## 2. Quick changes (settings only)

| # | Change | Where | Why | Battery |
|---|---|---|---|---|
| 2a | **Codec by laptop, not only by phone** | `sessions.best_codec` (H.265 whenever the phone encodes it; owner's choice 2026-12-08 for busy Wi-Fi) | Software H.265 decode costs about twice H.264. Owner decides from §1's numbers: e.g. H.264 when there is no VA-API path and the CPU is weak, H.265 kept on a clean link or once §4 decodes in hardware. | Less with H.264 on CPU |
| 2b | **Make sure SDL draws on the GPU** | `sessions.scrcpy_env`; scrcpy's log should say `Renderer: opengles2`/`opengl` | A `software` renderer also draws every frame on the CPU. `LIBGL_ALWAYS_SOFTWARE` is set only for `vmwgfx`; add `--render-driver=opengles2` if needed. | Less |
| 2c | **Laptop Wi-Fi power saving off while a window streams** | the agent's `renew_link(streaming=True)` path, laptop side (`iw dev <if> set power_save off`, back on when the last window closes) | Power save batches packets: looks like stutter. The phone side already does this through the companion. | A little more, only while streaming |
| 2d | **Faster CPU policy while streaming, plugged in only** | kite-power / the power modes | A Celeron on Balanced ramps too slowly for software decode. Never in Battery saver; only on mains while a window streams. | More, plugged in |
| 2e | **Fewer pixels on scaled screens (trial)** | `sessions.follow_display` (and the window's size in pixels) | The Mac asks for 70 % of its pixels and scales up. The owner tried fewer pixels on KiteOS on 2026-12-08 and went back to the laptop's own (see the comment in `scrcpy_env`), so this is a measured trial on the Fujitsu's scaled screen only, his call. | Less |

## 3. Scrolling (port the Mac's tuning)

In the touchpad path for phone windows (compositor `kite-wayfire` plug-in
and/or kite-phone's input handling):

- fractional scroll steps from libinput's continuous values, **64 points per
  wheel step** (the Mac's `Geometry.trackpadPointsPerNotch`);
- **one axis per gesture**: accumulate the first 3 points, lock to the larger
  axis, zero the other until the next gesture begins (the Mac's
  `ScrollAxisLock`);
- **a short glide**: pass kinetic/momentum events at 40 %
  (`Geometry.momentumShare`), or none if the finger-drag path is kept;
- keep the finger-drag mode (2.1.20) if the owner prefers it, but add the axis
  lock there too: it is what made the Mac feel steady.

Code to copy from: kite-phone-mac `Sources/KitePhoneStream/Geometry.swift`
(`scrollAmount`, `ScrollAxisLock`, `momentumShare`) and its tests in
`Tests/KitePhoneStreamTests/GeometryTests.swift`.

**Built 2026-12-11 (plug-ins 0.5.23, `kite-phone-keys` +
`src/kite-phone-glide.hpp`, meson test `phone-glide`).** Why there was no
momentum: Wayland sends none (the touchpad only says "stop" at the lift), SDL
makes none and Android does not fling a wheel step. The plug-in takes
touchpad (finger) scrolling over a phone window, scales it, locks one axis
per gesture, and after a quick flick sends a glide of its own through its
virtual pointer. The values, tuned with the owner on the Fujitsu, are
`[kite-phone-keys]` options in `wayfire.ini` and apply on the next swipe
(`kite-shell-config build` rewrites the file at sign-in, so a tried value is
put in KiteOS's own `wayfire.ini` or the plug-in default to keep it):

| Option | Default | Meaning | How it was found |
|---|---|---|---|
| `scroll_speed` | 2.5 | times the Mac's pace (1 = 64 points of finger per Android scroll step, the page under the fingers) | 1 felt too slow; before, 6.4 (SDL's 10 points a step) |
| `glide` | 0.5 | the glide's share of the fingers' speed at the lift | the Mac's `momentumShare` is 0.4 |
| `glide_from` | 2200 | points a second the fingers must move at the lift to glide: a slow scroll stops where it is | owner: momentum only for a fast scroll |
| `glide_time` | 500 | ms for the glide's speed to fall to a third (as iOS/macOS) | 500 with a 600 cut-off ran on too long; with only hard flicks gliding, 500 felt right |

The final values were set by the owner himself with a temporary slider
window that rewrote `[kite-phone-keys]` while he scrolled X (2026-12-11);
the four were tried in steps before that (2.5 / 0.4 / 600 / 250 and 350).

Also fixed: the fingers' speed is taken over the last 80 ms; fingers still
for 50 ms before lifting do not glide; new scrolling, a pointer movement or a
click stops a glide; a mouse wheel and scrolling with a modifier held are
left alone. Battery: a few sums per scroll event, and a 16 ms timer only while
a glide runs (1.5 s at most).

**Lesson:** a Wayfire plug-in cannot be reloaded by taking it out of
`plugins` and putting it back: the old copy stays mapped ("(deleted)" in
`/proc/<wayfire>/maps`) and keeps running. Sign out and in to try a new build.

**For the other editions:** the Windows port (kite-phone-windows) scrolls a
touchpad as a wheel today; the same four values and rules (finger pace ×2.5,
axis lock from the first 3 points, glide only from 2200 points a second, 50 %
of it, falling to a third in 500 ms) are what to port there. The Mac keeps
macOS's own momentum at 40 %.

## 4. The real fix: decode on the GPU (a week or more)

Option A (the Mac's way, recommended): **KiteOS Phone's own client**
instead of the `scrcpy` program for app windows.

- Python keeps the scrcpy-server protocol and controls (push the server, one
  file per session because the server deletes its own jar; `adb forward`
  `localabstract:scrcpy_<scid>`; the video socket header and 12-byte packet
  headers; the control socket's messages).
- GStreamer does the picture: `appsrc ! h264parse ! vah264dec !
  gtk4paintablesink` (or `waylandsink`), H.265 the same with `h265parse !
  vah265dec`, inside the kite-decor window. Frames stay on the GPU from
  decode to screen.
- The protocol is mapped out, tested, in kite-phone-mac:
  `Sources/KitePhoneStream/StreamSession.swift` (connect, sockets, retries),
  `StreamProtocol.swift` (headers), `ControlMessage.swift` (every control
  message incl. RESIZE_DISPLAY 21, START_APP 16, RESET_VIDEO 17),
  `ServerArguments.swift`, `NALUnits.swift`, with their tests.
- Lessons from the Mac port that apply here:
  - scrcpy-server 5.0.1 **deletes its own jar on start**: push it for every
    session, to its own file (`/data/local/tmp/kitephone-<scid>.jar`).
  - A flex display's resize only clips the long side to `max_size`
    (`Size.constrain(..., false)`): scale **both** sides yourself or a
    full-screen window gets bars at its sides.
  - Count a stream that never showed a picture as a quick failure, so a
    dropped adb link while pushing gets its retry.

Option B (smaller): build scrcpy with FFmpeg's VA-API hwaccel. Decoding
leaves the CPU, but each frame is copied back for SDL and it is a patched
scrcpy to keep up. Less gain.

Expected gain (A): per-window CPU from most of a core to a few percent,
several windows smooth at once, and less battery, which KiteOS's
battery-first rule favours.

### Built 2026-12-11 (option A): `kite-phone-window`

KiteOS Phone's own window, `usr/lib/kite/phone/kite-phone-window` with
`kitephone/client/`:

- `protocol.py`, `control.py`, `server.py`, `android.py`, `geometry.py`:
  the scrcpy-server protocol, ported from kite-phone-mac's Swift with its
  tests (`tests/shell/test_phone_client.py`). `server.request_from_scrcpy_args`
  takes the very options the agent gives scrcpy, so the agent only swaps
  the program (`sessions.OWN_WINDOW`).
- `video.py`: `appsrc ! h26xparse ! vah26xdec ! waylandsink`, the sink drawing
  on a subsurface of the GTK 3 window's own Wayland surface (GTK's handles
  through ctypes; waylandsink is given GTK's Wayland connection). Frames stay
  on the graphics chip. GTK 3's own GL area (`gtkglsink`) was tried and
  copied every frame (13 % of a core against 2.8 %).
- `window.py`: a GTK 3 window without a title bar of its own, so kite-decor
  draws KiteOS's (Back, fit); app id from `SDL_APP_ID`; click = touch, right
  click = Back, middle = Home, touchscreen = touches, scroll as SDL's units
  (kite-phone-keys has tuned the touchpad), typing as text; a following
  window resizes the phone's display; "INFO: N fps" for the agent.
- The agent asks `kite-phone-window --check CODEC` once per codec and uses it
  where it answers yes (a VA-API decoder, waylandsink, a Wayland screen);
  scrcpy elsewhere, and for a window that exits 75 (no picture). In the
  agent's environment `KITE_PHONE_WINDOW=scrcpy` keeps scrcpy.

Lessons from making it fit (owner's screenshots):
- A subsurface's position applies only when its window commits, and a still
  GTK window does not: the picture sat at the window's shadow corner until
  focus changed. The picture now takes the whole area (the sink centres it
  with bars, so its corner never moves) and the window is drawn again when
  the sink's surface appears and as it settles.
- The video buffer is timed by the quickest arrival of the last 4 s, not the
  first frame (a late first frame held every frame after it: "touch very
  delay"). GStreamer adds 15 ms (measured) on top of the buffer.

Measured on the Fujitsu (Iris Xe), X on 5 GHz: 28–30 fps at 2.5–2.8 % of a
core for the whole program, against stock scrcpy's 2.8 % (this CPU decodes
easily either way); side by side on the same display with the same
settings the owner found the own window better (2026-12-11). Not tried on
the Chromebook yet, where the processor is the weak part.
`tests/measure/phone-gpu.py` compares the two (`--display ID` for a phone
window's display); `--display-id` in the client shows an existing display.

## Suggested order

1. Measure (§1) on the Fujitsu and the Chromebook, write the numbers here.
2. 2b (GPU renderer) and 2a (codec) with the owner's call: likely most of the
   gain on the Chromebook.
3. 2c, 2d; 2e only as a trial he asks for.
4. §3 scrolling.
5. §4 GPU decoding if it is still not smooth enough.
