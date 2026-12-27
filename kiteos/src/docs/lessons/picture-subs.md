# Picture subtitles in Video (27 December 2026, branch claude/picture-subs)

Owner: "picture subtitles from DVDs and Blu-rays in Video". **Done; for the next release (kite-shell's version is not raised here).** No new dependency.

## What is shown
- In films: Blu-ray PGS (.mkv, .m2ts, .ts), DVD VobSub (.mkv, .vob, .mpg, .mp4), television's DVB (.ts). Beside them: `.sup`, `.idx` + `.sub` (every language a line in the menu), a `.sub` alone (guessed colours);
  a `.sub` with words (MicroDVD) is told apart by its first bytes. The menu, the default (a file beside the film first, else the first track) and Off are the same as for words.
- A .vob: GStreamer's demuxer takes only the streams that begin in the first two seconds. It is told of them all: by 28 MB of samples of the file (`picfile.streams`), or by the `.IFO` beside a `VTS_01_1.VOB`,
  which has the languages and the colours too. A track with very few lines may not be found without the .IFO.
- **Forced subtitles: "Off" is off**, also for those a disc marks as forced, as mpv and VLC have it (from what is known of them, not tried side by side). A film's own forced track is a track in the menu.
- For a screen reader the menu's line says that these subtitles are pictures and cannot be read out.

## How
- `picsub.py` decodes (Python, no GStreamer): pixels as one byte each and a table of colours, so a fade is new colours only. GStreamer's own (dvdspu, dvbsuboverlay) paint into the frames of the film, which would then not go to the
  compositor by themselves any more. The same pixels as ffmpeg's for all three kinds (compared in a container; guessed colours: 1 of 255).
- `substream.py`: **no subtitle goes on to a sink of GStreamer's, words neither.** They are taken out at the pads before playbin's choice between the tracks and put in one timeline; one timer waits for the next change.
  Found: **choosing other subtitles hung the released Video for good, at the first time when paused, else once in about thirty changes** (GStreamer 1.26: a jump's "flush" is let through for the chosen track only,
  and waits for the thread of the other one, which waits in the sink). Waking the sink by hand made it rarer, not right. 6,000 jumps now without one. `set_property()` keeps Python's lock: never for playbin's tracks with probes in Python.
- `subwords.py`: words. `.ass` is read by ourselves, in a film too (playbin gives it as it is while it has no text-sink of its own): what is said at the foot, signs at the top, drawings left out. Letters that are not Unicode are guessed.
- After the audit: docs/lessons/audit-24-video.md. **What a handler or probe in Python keeps must never lead back to its pipeline or pad: neither is freed then.**
- `picview.py` draws over the hole of `under.py`; `picsub.place()` says where. A canvas of another shape than the film (1920x1080 over 1920x800) is as wide as the film and higher: the letters are as large as they were made and may lie in the black bar;
  what would lie outside the window or under the controls is moved, upper and lower lines each together. (mpv squeezes them into the picture.) DVDs' canvas is 16:9 or 4:3.
- A jump into the middle of one: `substream.before()` reads the ten seconds before with a second demuxer (words in .mkv too; it replaces subline.py).

## Found on the way and mended
- `.ass` and `.ssa` files beside a film never showed anything (GStreamer has no reader for the file): `subwords.Styled`.
- A pause while a film was still loading was forgotten.

## Proved
- tests/shell/test_apps_picsub.py (pixels, places, files, 10,000 damaged pieces, hostile sizes), test_apps_picfilms.py (films made by picfilms.py, through playbin); most shown to fail without their code.
- Desk: 1366x768, 1920x1080 at 125 %, light, dark, full screen, 380 px, the three ways of drawing, clicks through, the menu by keyboard. By hand: `python3 tests/shell/picfilms.py FOLDER` makes the films.

## Cost
Nothing without picture subtitles (one thing less runs: no sink that waits). With one every four seconds: not to be told from none (10 ms a second both). A picture of the whole full HD screen every second: 86 ms a second,
the window held up 33 ms at most. Unpacking: 10 ms for two lines of full HD, 0.4 s for the worst full screen, on the film's thread and ahead of its time.

## Left
- Not tried: a real Blu-ray or DVD copy, the Chromebook, Orca's voice.
- Not done: menus and discs (not asked for), colours that change within a line (CHG_COLCON, karaoke), DVB letters by number and its newest packing, XSUB (.avi).
