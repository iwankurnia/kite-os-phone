# Hand-over: what was left in the media apps (`wip/media-rest`), 27 December 2026

**Proven on a laptop in containers, nothing of it on the phone.** Decisions and the apps themselves: `docs/MOBILE-APPS.md`.

## Notes scrolled and zoomed: the compositor moves the pages
At rest the window has the pages, as before: writing, lasso, eraser and typing are drawn there, nothing new lies between a finger and its line. While pages move they are pictures
under the window (`kitemedia/paper.py`), and the window is clear there but for what is chosen or typed. A notebook of 40 full pages (300 strokes each), `tools/local run OUT --fluid notes`:

| Movement | Notes' processor time, ms, before to after | Refreshes missed |
|---|---|---|
| A page dragged for 0.9 s | 1,180 to 120 | 16 to 1 |
| Thrown | 1,280 to 270 | 14 to 0 |
| Two fingers closer | 600 to 290 | 9 to 0 |
| Dragged while zoomed | 480 to 80 | 11 to 0 |
| Two fingers away | 750 to 370 | 11 to 2 |
| A line drawn; zoomed far in | 60, 70 to 80, 60 | 0 |

- The first line after a scroll has to bring the pages back into the window, as each scroll did sixty times a second until now.
- A page that is not there yet is drawn a third as large first (a third of the time), on another thread, one at a time; then sharp. The three before and after are there small.
- **Memory:** 44 MB of pictures at most but for what is in sight; far pages of a notebook leave the memory too. 99 MB before, 89 after, the same way through 40 pages; 119 when rubbing out, lasso and typing come after it.
- **It could have gone round in circles** (drawing what was thrown away a moment before, for ever, with the battery): it did, zoomed in, in the first version. `test_paper.py` runs every size and place until
  nothing is asked for, and the films fail when Notes works while nobody touches it.
- Zoomed further than one picture holds (1.6 times), what is in sight has a second, sharp one: people zoom in to write. Until now each of their lines drew the page anew.
- Rubbing out, undo, the lasso and typing draw their own part of a page again and no longer all of it. A swipe of the eraser over a full page: 260 ms; no film of how it was.

## Nothing written is lost
- **Typed words** are on the disk a second after the first one that is not there. The laptops' version waited for a pause of a second, and then another 1.5: who typed on was never saved.
- **Lines** too: a second after the last one, every three seconds while one writes on (never, before).
- Another thread waits for the disk (`window._write_aside`); whatever needs the files waits for it (`_written`). Tests with a disk that stands still, one that is full, and another computer's strokes
  in between: `kiteos/src/tests/notes/test_saving.py`.
- A long notebook is opened without reading it (each page was read and kept). Pages with a merge's marks or cut short are still told at once.

## The others
| Point | Now | Test |
|---|---|---|
| Screen recording and a power cut | recorded as a transport stream (`.ts`), an MP4 without encoding again at Stop; `rescue()` makes one of what a power cut left. Written through a pipe: into a file FFmpeg writes only every 256 KB, and the real wf-recorder, killed after nine seconds of a quiet screen, left nothing at all. No room for the MP4: the `.ts` stays | a piece cut in the middle becomes a film with sound; the real wf-recorder, killed while a film plays |
| Camera's films, Sound Recorder | could be played before already (fragments, MP3 frames); now all three are written out every five seconds while they grow, not after Linux' half minute | |
| Edits of a PDF with a password | on the disk, closed with that password (AES-256-GCM, scrypt), and asked for when it is opened again | `preview-kept-locked`, `test_audit.py` |
| Where a photo was taken | one `kiteapps/place.py`: JPEG and what lies behind it, HEIC, AVIF, JPEG XL, PNG, WebP, TIFF, RAW and CR3, MP4, MOV. Without exiv2, which the image has not: 450 lines, and nothing is decoded. A track of places (action cameras) cannot be taken out: Share says so | files made by hand after the standards, and hundreds of damaged ones |
| A list called like a film | Video asks, and says which computers it would ask; Music and the list of videos never open one. **Music went there when it looked through a folder, without a tap** | `video-a-list*`, `test_audit.py` |
| Sound Recorder paused | lets go of the microphone 0.3 s later, and the sign goes out. Other systems' sign follows whether the microphone is open; an app that pauses and keeps it open looks as if it listened | `test_a_pause_lets_go_of_the_microphone` |
| Two fingers, two taps | tested in Photos and PDFs: `pinch X Y FROM TO`, `twice X Y` are steps of a screen now. A PDF had no two taps: it has | `preview-pinch*`, `preview-two-taps`, `preview-pdf-*` |

## Mended on the way
- The list of videos says how long each is; the shared thumbnails keep it (`Thumb::Movie::Length`), so it is looked at once.
- **Photos has albums:** the folders in Pictures (Camera, Screenshots, ...) as chips over the months. Until now a screenshot had to be looked for among all.
- **Crop has shapes:** free, 1:1, 4:3, 16:9 (upright for an upright photo); the frame keeps it while its corners are pulled. A finger beside the frame leaves it
  alone: it began a new one, and the frame was gone.
- Music's rows ended in "Paper Ski...": the album, and the length behind it was never seen. Now artist and length.
- `kitemobile/motion.py`, `kitemedia/under.py`: the two Wayland calls of every frame no longer hand Python to another thread each time; beside one that loads pictures the next call waited up to 5 ms.

## In others' areas, small
`kitemobile/motion.py` (above), `kitemobile/strips.py` (two functions taken out of the class, for `paper.py`), `tests/mobile/inside.py` and `checks.py` (steps; `says =` finds names too).
Shared with the laptops: `kitenotes/canvas.py`, `model.py`, `window.py`, `render.py`; `kiteapps/place.py`, `screenrec.py`, `recorder.py`, `common.py`; `kite-camera`, `kite-video`, `kite-music`,
`kite-screenshot-app`, `kitefiles/mediainfo.py`. What laptops gain: `docs/desktop-lessons/apps.md`.

## Left, and why
- Edits of a PDF into which another one was put are in memory until saved: the state names both files.
- Tracks of places in films are told, not taken out: each maker has its own, and the film would have to be written anew.
- HEIC and RAW were tested with files made by hand after the standards, not with a real camera's.

## Only the phone can tell
- Notes: scroll and zoom a full page, then write at once; `kite-wf call kite-mobile/frames` as in `audit-fluid.md`. If the first line after a scroll comes late, `SETTLE_MS` in `kitenotes/canvas.py` smaller.
- The microphone's sign goes out in a pause, and the first word after "Go on" is in the recording.
- A screen recording, stopped, and one ended by holding the power button.

## Runs
Laptop, `tools/local round` before main was merged a second time: lint, unit, 300 screens, touch 152, typing 54, together, PINs, effects, soak, measurements, chip and KiteOS's own tests: all green.
GitHub at the same state: Phone apps 52044699607, KiteOS tests 52040488367. Phone screens 52040482672 was stopped: 4 parts of 4 had their pictures, touch and typing green, and then a test of mine waited for ever for wf-recorder.
After the merge (0f654e2), all green: Phone screens 52049848592, Phone apps 52049851907, KiteOS tests 52049855902; on the laptop the films, 87 screens and 23 effects of these apps. The last commit after that (the eraser knows where each
line is) ran on the laptop only: Notes' tests, films and screens.
