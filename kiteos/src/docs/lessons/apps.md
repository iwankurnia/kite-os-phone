# Apps, video and toolkit: the phone's lessons on the desktop (26 December 2026)

The lessons' texts: `kite-os-phone/docs/desktop-lessons`. One line each: done / was there / left out and why / what only real hardware can show.

## RANKED's first lines
- **Paste moves what a web page's words name**: done. Plain words are copied, never moved (`kitefiles/names.py`, `parse_clipboard(plain=True)`).
- **One song whose name is not UTF-8 ends Music's scan**: was there (`kiteapps/music.py`: `file_uri` works on bytes, titles go through `names.shown`; 2026.12.19).
- **`test_start_app` twice in test_phone_client.py**: done, both run. No other test file has a name twice (looked through with `ast`).

## Files' interrupted copies and undo in several steps, read again
- Continue put a folder into one of the same name that was there before the copy, without a question: it asks, as the copy itself did.
- Continue asked about each link it had made itself, and about files on drives that keep no dates.
- Two windows could continue the same copy in the moment before the first had written its note.
- A Continue that ended for want of room, and a copy whose stick was pulled out, are offered again when there is room or the stick is back.
- Half files of a "keep both" name stayed. The card's bar stood still while files that were there were passed over.
- Ctrl+Z twice in a row reversed two things at the same time, though the first may need the second. They wait for each other now.
- "Undo" on the notice "Moved to the Trash" undid whatever came last, a rename for instance: it undoes what the notice names.
- An undo that is stopped keeps the rest for the next Ctrl+Z, also inside one large file.

## apps.md
- **5, Preview sharp at 200 %**: was there (`kite-preview`: `open_picture` and `need_sharp` count `get_scale_factor()`; 2026.12.18).
- **6 and video.md 1, Video hands its picture to the compositor**: done, and the default where there is VA-API (`kiteapps/under.py`; `waylandsink` on a surface below the window, which has a hole there).
  The same film, 1080p60 H.264, in the sandbox desktop with the graphics chip; % of one processor core, Video + compositor:
  | | GTK's GL sink (till now) | under the window |
  |---|---|---|
  | window 960 x 600 | 58 + 5 | 8.5 + 5.4 |
  | full screen 1366 x 768 | 71 + 1.4 | 7 + 2.3 |
  | 125 %, dark, 1920 x 1080 | 71 + 2 | 13 + 7 |
  | covered by another window | 30 + 4 | 6.5 + 0 |
  | minimised | 31 + 1 | 6.3 + 0 |
  | H.264 decoded by the processor | 88 + 6 | 33 + 7 |
  | MPEG-4, 1080p30, decoded by the processor | 26 + 3 | 16 + 3 |
  | the window dragged smaller: longest hold-up | 485 ms | 197 ms |
  Pictures compared with GTK's at 100 % and 125 %: the same to the pixel (mean difference 0.15 of 255, the pointer in it). Seen and right: subtitles, controls, "Resumed at", full screen, snapped, maximised, pause and resize,
  Task view, taskbar previews, covered and back, minimised and back, odd pixel shapes, sound only, damaged files, one film after another in the same window, the end of a film.
  What had to be solved: the compositor reads YUV as BT.601, so the video unit makes RGB first; the window must call itself see-through before the first frame, or the picture gets no turn for good; a picture that waits for the
  window's frame locks wlroots and the sink; new surfaces under the same window are not shown a second time; Wayfire moves subsurfaces at once while a dragged window still shows its old frame (the window draws
  black round a smaller hole meanwhile: nothing of the desktop in 226 frames at an ordinary pace; with a recorder slowing everything and 550 px in half a second a strip showed for a frame or two).
  Falls back to GL, then to cairo, by itself: no VA-API, no format, an error at the start or in mid-film (goes on at the same place), or a picture that gets no turn (looked at once, 2 s after a film began).
  Off: `"picture": "gl"` in `~/.config/kite/video.json`; `KITE_VIDEO_SINK=gl` for one start. Only real hardware can say: the battery, AMD, screens of two graphics chips.
  **Camera** the same way (test picture; the owner's camera was not switched on): 720p raw 18 % of a core against 61; 1080p JPEG 61 against 101. Mirror, photo, recording, flash, settings menu, resize seen.
  Intel's unit reads the full range of a camera's JPEG as a film's narrow one, so the program asks it: one tiny test picture with the picture's own colour description, compared with the exact sums (0.03 to 0.2 s, on a thread). Wrong
  colours are taken back beforehand by the unit's own contrast and brightness (within 3 of 255 then), or GL draws the picture. Off: `"picture": "gl"` in `camera.json`.
- **Found on the way: Camera went on behind the lock screen**, its light on, though its own document promised otherwise. It waits for the lock's name on the bus now, in every way of drawing; and on another desktop it stops (never did with GL).
- **Found on the way: upright films of a phone lay on their side.** The turn that the file asks for was never applied, in any of the ways. It is now, in all three.
- **video.md 2, a camera's JPEG on the graphics chip**: left out. Measured: `jpegdec` 20.8 % of a core for 1080p30, `vajpegdec` 11.7. But photos and recordings take their frames there and would need them back; the unit's
  range fault (above) would go into the photos themselves; and which broken JPEGs it takes only several real cameras can show. In `docs/CAMERA.md` under Later, with the reason.
- **7, apps opened from Files get a scope of their own**: was there for Files, Preview, Music, Camera, Terminal. Done for the rest: Settings (Bluetooth, Troubleshoot), the Phone app,
  Machines, Screenshot's "open in Preview", and Quick settings, which started the Phone app inside the desktop's own protected scope. One helper, `kiteui.launch_context()`; a test looks through all packages.
- **8, both tables**: was there: Preview, Notes and the Text Editor write to the disk before the old file goes; sources of a move go after `syncfs`; a file that grows while it is moved; Compress' odd
  names; an archive that fills the drive; a PNG of 60,000 px; a half-downloaded picture's thumbnail; names that are no UTF-8; "²" as a title; covers without an album; Music's first scan kept;
  Camera's photos; read-only files; Reload of a file that is gone; a recording whose app was ended; the password in a network address; a strange notebook; Files awake while it copies;
  the Text Editor's `match_style` (a scheme file of its own).
  Done now: Screenshot's "Save as" writes whole or not at all (`common.write_over`, which Preview uses too); "Invalid argument" of a FAT card says which signs it does not take;
  `libarchive-tools` among GitHub's test tools (the local test image is made anew once for it).
- **8, last line, Share without the place**: the desktop has no Share; the one place that hands files to somebody else is Settings > Bluetooth > Send files. When a chosen photo or film says where it was taken, a tick "Leave out where the
  photos were taken" is there, set (the owner may prefer it unset: `btfiles.py`, one word). Copies are sent, one's own files keep it (`kiteapps/place.py`, the phone's, with its tests). Tried with a stand-in for the Bluetooth service.
- **Smaller**: was there: a film that does not start with GL, the words for 4 GB on FAT, Music's clock (`kiteapps/ticker.py`), headphones (`kiteshell/unplug.py`).

## mobile-kit.md
- **2, contrast and names of icon buttons**: was there (`kite_muted` 0.70, `kite_accent_text`, `kitespoken.py`). Measured again for every accent a wallpaper can give: 5.0:1 at the least.
- **3, lists that glide for touch**: done, every scroller of every KiteOS program and the shell (`ui/kiteglide.py`). GTK still drags the list with kitetouch's hold-to-grab rules; only what follows the lift is replaced, for a finger only.
  Measured in the sandbox desktop with a made finger, 200 px in 0.12 s: 700 px of gliding where GTK gave 380, then a stop. Files (icons, details), Settings and Start's list tried: a tap while it glides stops it and
  presses nothing (GTK's own pressed the row), a held chosen file is still dragged, Home and the wheel take over. Nothing runs at rest. How it feels only a real touch screen can say.
- **6, a colour asked for in the wrong state**: done in Settings, Quick settings, Start's letters, the on-screen keyboard, the Phone app, Machines and Drives. Files' icons left: measured there, 10 µs a call against 6,
  only for icons that are chosen or pointed at, and in the wrong state on purpose (the cell's own state would give the colour of chosen words).
- **7, a pressed row stays grey**: done (`kitetouch._unpress` looks at row after row first).
- **8, scroll bars wake a hidden window**: done. Measured in the sandbox desktop: Settings minimised just after a scroll woke 20 times in 10 s, for good; now 0. `kiteui.Window` looks once, 3.5 s after it lost the focus,
  whether it still gets frames; if not, the bars are put away. Costs two one-shot timers each time a window loses the focus.

## system.md
- **7, the wallpaper listed twice**: was there (`appearance.py`, `add_thumbnail` replaces, and nothing is added before the list is read).
- **16, content of scrollers**: `kiteui.let_go` was there and used in Settings, Files, Notes. Added for the pages and dialogs of Machines, the Phone app, Notes' templates, Video's and Camera's menus. Opening and closing each app four
  times in the app host and counting the widgets left: the Text Editor kept every closed window with its text (its menu held it: `kiteui.menu_of`), Settings kept every closed window (a signal of GTK's settings). Both 0 now, as
  Calculator, Clock, Files, Paint and Sound Recorder.

## Tests
`tests/shell` whole (four parts, the laptop at load 20): all pass but `test_settings_problems`, `test_existing_apps::test_driver_window_data`, `test_cast_media` and `test_cast_engine`, which fail the same on `claude/interrupted-copies`.
`tests/notes/run.py` 104, `tests/machines/run.py` 117. In a desk, with a screen: the toolkit's and the touch tests, 182 (two of `test_touch_grab_flash.py` had a stale stand-in: mended). New verb for the desk: `desk swipe`, a finger that flicks.
