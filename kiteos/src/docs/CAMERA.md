# KiteOS Camera (kite-camera)

Owner's request, 2026-12-03: "I want you build an camera apps for kiteOS". A
proper kite-* app in the KiteOS design language, like Music, Video and Preview.
"Camera" in menus; `kite-camera`, `org.kiteos.Camera`, `kite-camera.desktop`.

## What good laptop camera apps do (feature level only)

| | GNOME Snapshot | Windows Camera | macOS Photo Booth |
|---|---|---|---|
| Modes | Photo, Video | Photo, Video, Document, Barcode | Photo, 4-up, Video |
| Shutter | big round button; Space | big round button; Space/Enter | button; countdown with a flash |
| Timer | 3, 5, 10 s | 2, 5, 10 s | always 3 s (can be turned off) |
| Switch camera | button when there are several | button | menu |
| Mirror | preview mirrored | front camera preview mirrored | preview mirrored, "auto flip" of saved items |
| Last capture | thumbnail, opens a viewer | thumbnail, opens Photos | strip of thumbnails |
| Settings | picture and video format | photo/video quality, flicker reduction, framing grid, Pro controls | effects |
| Privacy | camera through the PipeWire portal (the system knows) | the camera light, a tray mark | the camera light |

What they share and KiteOS takes: one big shutter in the middle of a bar,
Photo and Video as two modes, a timer, a camera switch when there is more than
one, a mirrored preview, the last capture one click away, quality from what the
camera offers, and plain error pages when there is no camera or it is in use.
Not taken: effects, documents and barcodes, Pro controls (later, below).

## v1 (built)

- **Live preview** of the chosen camera, black around it, kept to the
  picture's shape. **Photo** and **Video** as one segmented control on the
  picture, just above the shutter (P, V): KiteOS's 36 px group in a dark
  see-through track with white words, the same in light and dark modes,
  hidden while a video is recorded or the timer counts (P and V do nothing
  then either). It sits there, not in
  the title bar, because it says what the shutter does (as in phone and
  Windows camera apps); the title bar keeps the window's name, the status tag
  and the settings.
- **Shutter**: a round button in the true centre of the bar under the
  picture (accent disc for photos, red for videos, a white disc with a red
  square to stop); Space, Enter and the Camera key. Its neighbours are the **timer** (off, 3 s, 10 s;
  T; the seconds show beside the clock; large numbers count down over the
  picture; Esc or the shutter cancels) and the **camera switch** ("Switch
  camera", C; a camera body with two turning arrows in it, drawn at 20 px;
  only when there are two or more cameras; its place is kept empty otherwise
  so the shutter stays centred; a short note names the camera switched to).
  Timer and switch are the same filled 52 × 36 px buttons, so the three read
  as one group round the shutter. While the timer counts, the mode, the
  camera, the size and the mirror stay as they are. On a page with no picture
  (no camera, an error) the whole group is hidden. On the left edge the **last photo or video**
  (a 44 px picture with a play mark for videos): it opens in Preview
  (`kite-preview`) or Video (`kite-video`), else the default app. On the right
  edge, in Video mode, the **microphone** switch and, while recording, the
  microphone's **level** (a thin bar; the "level" element, 10 updates a second,
  only while recording). The microphone, when on, has the timer's "on" look
  (soft accent); it cannot be changed while recording.
- **Photos**: the next frame from the camera (one pad probe, removed after
  that frame), converted off the main loop, saved as JPEG (quality 92) in
  `~/Pictures/Camera/Photo 2026-12-03 14-05-33.jpg` (" (2)" for a second one
  in the same second), a short white fade over the picture. Taken from the
  camera before the preview is mirrored.
- **Videos**: H.264 + AAC in MP4, `~/Videos/Camera/Video ... .mp4`. The
  pipeline is played again with a recorder in it (the preview pauses for a
  moment at start and stop; it keeps the recording code simple and robust).
  Encoder: VA-API (`vah264enc`, `vah264lpenc`, from plugins-bad) when the
  computer has it, else x264 (`ultrafast` on four cores or fewer and in
  Battery saver, else `veryfast`; zero latency; about 0.14 bit a pixel: 720p30
  3.9 Mbit/s, 1080p30 8.7 Mbit/s). A hardware encoder that fails is retried
  once in software. MP4 is written in fragments while recording (a crash
  leaves a playable file) and given one ordinary index at the end. Sound from
  the default microphone (`pulsesrc`, PipeWire answers) when "Record sound"
  is on and a microphone exists; without one the video is saved silent and
  the window says so. Elapsed time over the picture and in the title bar's tag.
  A freedesktop thumbnail is written so Files shows the video at once.
- **Mirror**: the front camera's preview is mirrored by default (as a looking
  glass); its saved photos and videos are not, unless "Mirror the front
  camera's photos and videos" is ticked. Both in Camera settings (the gear at
  the title bar's end); M flips the preview at once, without restarting the
  picture (not while recording or counting down). A camera that faces away is
  never mirrored, as on a phone (2026-12-10).
- **Upright when the screen turns** (2026-12-10): a tablet's cameras turn with
  it, so their picture is turned back to stay upright: the preview at once
  when the screen turns (GDK's monitor geometry changes; the turn is read
  from `wlr-randr --json`, no polling), photos and videos as they are taken (a
  video keeps the turn it started with). Which way a camera faces is not told
  by the firmware on every computer (the Fujitsu's says "unknown"), so with
  two or more cameras the sharpest faces away and the others face the person;
  a single camera faces the person (cameradata.facings, image_turn).
- **Picture size**: "Automatic" or any size the camera offers, each with its
  frame rate ("1280 × 720 · HD · 30 fps"). Automatic takes the largest size
  that runs at 24 fps or more: up to Full HD in Best performance and on the
  charger, up to HD in Balanced and Battery saver (`/run/kite/power`). While
  the camera runs, a file monitor on that file (no timer) restarts the picture
  when the power mode changes what Automatic picks; the menu shows it, as
  "Automatic (HD)". At
  each size Camera asks for the highest frame rate up to 30 and, at the same
  rate, an uncompressed format before MJPEG (no JPEG to decode for each
  frame). Remembered per camera.
- **States**, each a calm page with one action: no camera ("Connect a
  camera…", starts by itself when one is plugged in), in use by another app
  ("Try again"), access refused ("Try again"), disconnected while in use
  ("Use <other camera>" when there is one; carries on by itself when it is
  plugged in again), could not start ("Try again", or "Use Automatic" when a
  size chosen by hand would not start), and "Saving the video…". The page's
  button has the focus: Enter or Space presses it, never the shutter.
  Infrared cameras (grey only: face sign-in) are never listed.
- **Privacy**: the tag at the title bar's start says plainly "Camera on"
  (accent dot), "Recording 0:12" (red) or "Camera off"; the camera is opened
  only while the window is in sight (below), so the camera's own light is
  off whenever the window is not.
- **Keyboard**: Space, Enter, P, V, T, C, M and Esc as above; Ctrl+W and
  Ctrl+Q close. In the settings menu Up, Down, Tab, Home and End move (with
  an accent focus ring) and Space or Enter choose; nothing behind the menu
  reacts. The menu follows changes made while it is open (T, M, the
  microphone); its last item opens the Photos or Videos folder, by mode.
- Settings in `~/.config/kite/camera.json` (camera, size per camera, mirror
  choices, sound, timer, mode).
- Its own process (not kite-apphost): a pipeline holds the device, decoders
  and encoders; a crash there must not close other apps.

## Battery

The camera stream is the cost, so it runs **only while the window is in
sight**:

- minimised: Wayfire's IPC event `view-minimized` (one socket, events only;
  GTK 3 on Wayland does not say);
- the lock screen: its name on the session bus (events only; the window goes on
  being painted under it);
- another desktop, the screen off: the compositor stops asking the window for
  frames. While the camera runs, a one-second check compares frames the sink got
  with frames the window painted (a picture under the window is not GTK's: there
  one point of the window is painted once a second); two seconds of frames arriving
  and none painted stop the camera. It starts again on the window's next painted
  frame (a signal, no timer while stopped);
- sleep: logind's `PrepareForSleep`;
- closed: everything stops, nothing is left running (the device provider,
  the compositor socket, the logind subscription, the pipeline).

A recording is saved, never thrown away, when one of these stops the camera.
While recording, the screen is kept on (Wayland idle inhibitor and logind
"idle" block, as Video while playing), so screen-off does not end it.

While the window is out of sight Camera runs **nothing**: no pipeline, no
timer. While it is in sight: the pipeline, the one-second check, a file
monitor on `/run/kite/power` (inotify, no timer) and nothing per frame in
Python (photos use a one-frame probe). While recording: also
the encoder, the 10-a-second level messages and the one-second clock.

Measured in the test VM (test picture, 1080p, no GPU, software drawing):
about 86 % of one core while the window is in sight and 0 when minimised (the
pipeline is gone). On a laptop's own graphics chip (26 December 2026, test
picture, sandbox desktop): 720p raw 18 % of a core for Camera with the picture
under the window, 61 % with GTK's GL sink; 1080p JPEG 61 and 101 %, the test
picture's own JPEG encoding in both. A window that is only covered by another one
keeps the camera (the compositor still asks it for frames; Windows' Camera does the same). Real cameras: not yet measured.
Expected: a UVC camera at 720p30 YUY2 costs the USB transfer and one colour
conversion and scale per frame; MJPEG at 1080p adds a JPEG decode per frame
(software `jpegdec`); recording adds x264 (the heaviest part on the
Chromebook's N4020: `ultrafast` there) unless VA-API encodes. To be measured
on the Chromebook and the Yoga.

## Packages

Nothing new. Everything is already on the ISO or in kite-shell's Depends for
Video and Music: `v4l2src`, `jpegdec`, `videoflip`, `level`, `pulsesrc`,
`mp4mux` (plugins-good), `videotestsrc`, `audiotestsrc` (plugins-base), `x264enc` (plugins-ugly), `avenc_aac` (libav), `gtksink`
(gtk3), `gtkglsink` (gl); `vah264enc`, `h264parse` (plugins-bad, ISO only:
without them Camera uses x264). No camera app was on the ISO before (no
Cheese, Snapshot or guvcview). `libcamera` and the PipeWire camera portal are
not used (below).

## Trying it without a camera

`KITE_CAMERA_TEST=videotestsrc kite-camera` shows a test picture (SMPTE bars,
with the time when gstreamer1.0-x is there) in place of a camera; `,2` adds a second one (the switch),
`,busy`, `,denied` or `,failed` make the first start fail that way, `,tone`
records a test tone in place of the microphone. With no camera and no
variable, the "No camera found" page shows.

## Later

- **Cameras that V4L2 alone cannot drive**: MIPI cameras behind Intel's IPU6
  and newer (many 2023+ laptops, possibly the Yoga Slim 7 14IMH9) need
  libcamera and its software ISP, or the PipeWire camera portal. Camera would
  then take `pipewiresrc`/`libcamerasrc` from the PipeWire device provider.
  Not on the ISO; size and the Yoga to be checked first.
- A camera mark in the taskbar's tray while any app uses a camera (the
  shell's part: it can see `/dev/video*` users through PipeWire or `fuser`).
- Photos while recording; burst; a 2 s timer; a framing grid.
- Flicker reduction (50/60 Hz: the V4L2 `power_line_frequency` control),
  brightness and exposure (V4L2 controls), zoom.
- Hardware JPEG decoding (`vajpegdec`) for MJPEG at 1080p: the frame would have to
  come back from the chip for each photo and recording, and some cameras send
  JPEGs that only the software forgives. To be tried with real cameras.
- A shutter sound (an event sound, off in Do not disturb).
- Document and QR code modes.
- A recording that keeps going while minimised, if the owner prefers that to
  stopping (Windows' behaviour differs per app).

## Files

| File | What |
|---|---|
| `packages/kite-shell/usr/bin/kite-camera` | the launcher (its own process) |
| `packages/kite-shell/usr/lib/kite/apps/kite-camera` | the app: window, pipeline, recording, visibility |
| `packages/kite-shell/usr/lib/kite/apps/kiteapps/cameradata.py` | modes from caps, size choice, names, state machine, errors, prefs (no GTK) |
| `packages/kite-shell/usr/share/kite/apps/camera.css` | its look |
| `packages/kite-shell/usr/share/applications/kite-camera.desktop` | "Camera" in Start |
| `artwork/icons/kite-icons.py`, `symbols.py` | `kite-camera`, `kite-camera-switch-symbolic`, `kite-camera-timer-symbolic`, `camera-disabled-symbolic` |
| `tests/shell/test_apps_camera.py` | the tests |
