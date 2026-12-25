# Hand-over: media and tools (branch `wip/mobile-media`, 25 December 2026)

Files, Camera, Music, Video, Preview, Notes, Text Editor, Terminal, Calculator, Screenshot (with screen
recording), Sound Recorder, Paint and Font Viewer in phone form. Read `docs/MOBILE-APPS.md` first: decisions,
measurements, gaps. Faults that laptops have too: `docs/desktop-lessons/apps.md`.

## Done
- All thirteen have phone screens. Paint only says that it is made for a bigger screen and leads to Notes and
  Preview; that is on purpose.
- Code: `kiteos/src/packages/kite-mobile/usr/lib/kite/mobile/kitemedia/` (one module per app; Files is a folder),
  look in `usr/share/kite/mobile/media.css`. A phone window inherits the laptop's window class; the laptop's
  programs only had their drawing moved into `_build()`.
- Tests: `tests/media/` (38 unit tests), `tests/mobile/screens/*.screen` with `group = files|media|tools`,
  `tests/mobile/apps.py` (start time, memory, idle cost), workflow `media.yml` ("Phone apps").

## Half done
- No code is half done. The branch is not merged. At the time of writing it lacks main's 61a463d8; a trial
  merge gave no conflict.

## Runs
- Last fully green "Phone apps": 51676036045 (commit f6438b31). "KiteOS tests" on it: 51676036005, green.
- After merging main (commit 66f7cde4), all three started by the same push:
  - "Phone apps" 51729504249: unit tests, `--apps` and files green; media and tools not finished when I stopped.
  - "Phone screens" 51729504293: parts 2, 3 and 4 green; part 1 (Touch) not finished. Part 1 was red in
    51676035956, before the kit's a5fd7dc1, which may mend it: not confirmed.
  - "KiteOS tests" 51729504221: RED, 5 of 476, all about kite-update. It came with main: kite-update now takes
    only packages for its own processor and the tests' made-up releases did not name one. The calls and
    background branches show the same five. 61a463d8 on main addresses it; not yet run on this branch.

## Open faults and gaps
- Photo and PDF edits are only in memory until saved. A screen recording cut off by a power cut cannot be played.
- No search in handwriting; no RAW, night or panorama in Camera.
- Nothing has run on the real phone: cameras, focus motor, light, decoder to compositor without a copy, 60 Hz on
  the slow cores, jack and Bluetooth, SD card and OTG, the load of recording the screen.
- Pinch and double tap are untested: the test finger is single and slow.

## Needed from other tracks
- Shell: a volume key should call the GApplication action `shutter` of the app in front (Camera has it).
- Icons: `kite-torch-symbolic`.
- Image: `gstreamer1.0-libcamera`, `gstreamer1.0-pipewire`, `libarchive-tools` (kite-mobile depends on them).

## Worth knowing
- `kitemobile/window.py` is the kit's, but I changed it: the foot's height is applied on idle (`_room`).
- A page's `bar` and `words` belong to the kit; a method of that name is hidden without an error.
  `tests/media/test_names.py` guards this.
- An EventBox over film or viewfinder needs `set_above_child(True)`, or touches never arrive.
- waylandsink says "no size set" unless the size is checked first (`Picture.ready()` in `under.py`).
- Focus a text field with `form.focus_soon`, not at once, or the keyboard covers the window.
- LongList needs `near` set before it is filled, or thumbnails never load.
- A gesture of your own calls `kitemobile.touch.claim(gesture)`, never `set_state(CLAIMED)`.

## Next three steps
1. Merge origin/main (it brings 61a463d8), push once, and see all three workflows green; look at part 1 (Touch).
2. Merge this branch into main: the coordinator had it next in the order.
3. On the real phone: Camera and Video first, then recording the screen, then Files with an SD card and a stick.
