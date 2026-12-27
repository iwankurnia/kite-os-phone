# Audit: subtitles in Video, words and pictures (27 December 2026, branch claude/picture-subs at 481bc168)

By somebody who did not build it. The released app (8039e45d) and this one side by side, each on a desk of its own, with the same films; what is on the screen was noted every 15 ms. The films came from
ffmpeg and from tests/shell/picfilms.py. No product code was changed. **Nothing found stops a release; 1 to 4 should be mended before it.**

## Found
| | How bad | What |
|---|---|---|
| 1 | medium | **Each jump that looks for the line that is on leaves a pipeline and two file handles behind for good.** `substream.before()` on two.mkv or DVD.mkv: 6 handles after the first time, 86 after 41. With the usual limit of 1024, GStreamer began to fail before 530 (`gst_bus_timed_pop_filtered: ... poll != NULL`). In the app 53 handles became 142 in 2,600 random actions. What Video itself does at the limit was not tried. **The released app has it too** (`subline.py`, .mkv only); now it is also for pictures in .ts, .m2ts, .vob. Cause: substream.py:314, `track` holds the pipeline and the demuxer holds `track`. Mend, tried on a copy (6 became 4 and stayed there): keep the number of `demux.connect`, `demux.disconnect(number)` after the state NULL |
| 2 | medium, for a damaged or hostile file | **An .idx whose places have nothing of its language keeps a whole core busy: also when paused, also after another film was opened, until the window is closed** (998 and 1000 ms a second). 100,000 places into a .sub of 6 MB with packets of filling only. Cause: picfile.py:187, `steps()` searches up to 4 MB for each place and gives nothing back meanwhile, so `_work` (picfile.py:269) never sees that it was closed. 1,500 such places, as an .idx with the wrong number for its language would have: 5.6 s at each jump. Mend: `steps()` yields None (or asks a "closed" function) after each place, and stops after some 50 places without anything |
| 3 | low, worse than released | **A long line with a short one inside it is gone after the short one, also after a jump.** 5 to 9 s "two long", 6 to 7 s "inside two" in an .mkv, jump to 8 s: the released app shows "two long", this one nothing. (Played through, both lose it.) Cause: picsub.py:822, `Timeline.at` knows only the last line that began. Two lines that begin together: only the second is shown, as released. Mend: for words, all lines with start <= now < end, one below the other; this mends 4 in part |
| 4 | medium, new with .ass beside a film | **Drawings in .ass files are shown as words, and in place of what is said**: `{\p1}m 0 0 l 100 0 ...` is on the screen as "m 0 0 l 100 0 100 100 0 100", and the line said at the same time is not. A sign during a sentence takes the sentence away and does not give it back. Files with styles are full of both. Cause: picsub.py:135 takes the braces out and keeps the drawing; and 3. Mend: leave out what follows `\p1` (or higher) up to `\p0`, and 3. Tracks inside a film have the same through GStreamer, as released |
| 5 | low | **A recording whose shape changes (4:3, then 16:9) keeps the first shape for its picture subtitles.** Two .ts one after the other: the sink has 64/45, `pic_view.film` still says 1.333. So the pictures are laid on a film that is a quarter too narrow (from the code: such a file with subtitles was not made). Cause: kite-video:501, `set_film` only in `_ready`. Mend: also at `notify::caps` of the video pad, through an idle |
| 6 | low | **The limit of 64 MB for what is kept does not hold for long.** `Timeline.size` counts a picture when it is added and again, larger, when it is taken out, for it was made ready in between: -155 MB after 20 full HD pictures. Cause: picsub.py:795. Mend: count five bytes a pixel, ready or not |
| 7 | low | `ass.mkv` (7 KB, a try) is in the top folder of the repository since e0271a13. In the worktree it is deleted, but not committed |
| 8 | low | A subtitle file that cannot be read is chosen without a word: an .idx without its .sub gets its dot in the menu and nothing is ever shown. As released for damaged .srt; new for .idx and .sup |
| 9 | low, hostile only | Reading cannot be stopped: 60 MB of empty .sup pieces 1.6 s, a .sub of 286 MB without .idx 17 s, and each is read twice (for the menu and for the film). A DVB packet of 65 KB with 60 regions and thousands of tiny objects: 0.66 s on the film's thread |
| 10 | low | .ass beside a film: Cyrillic, Greek and Chinese code pages come out as Western letters (for .srt so too, as released); UTF-16 without its mark: nothing |

## Was so in the released app, and still is
`{\an8}` is shown as it is; a line with tags and a bare "&" shows its tags; .srt in Windows-1251 and -1253 comes out as Western letters, and the dash of Windows-1252 as a control character; WebVTT inside .mkv and .webm (as ffmpeg writes it) shows nothing;
a named pipe called film.sub holds the window up for good, in both.
The .vob from ffmpeg, opened paused at 5.5 s, showed the film's picture of 0.7 s in both apps (the subtitle was the right one for 5.5 s); not looked into further.

## Held
- **Words, played through:** .mkv, .mp4, a film without a picture, .srt beside a film: the same lines at the same moments (within 0.05 s), and .ass beside a film now shows. UTF-8 with and without its mark, UTF-16 both ways, Windows-1252; files that are empty, full of
  zeros, out of order, without a last blank line, with ends before beginnings; 3,600 lines in 0.25 s: as released or better.
- **Jumps, changes of track, Off and on, another file,** paused and playing: right, but for 3. The released app hung for good at the first change of track while paused; this one never did.
- Resuming in the middle of a line (words, DVD, .sup), Off for the next film, a film cut short, a film deleted while it plays.
- **2,600 random actions** (open, jump, drag, track, file, pause, sound, size, full screen; 5 to 400 ms apart, 19 films): always an answer, no traceback, no thread left (15 to 21), one film open. Memory 189 MB, 203 MB, 221 MB. 31 films opened and closed: every demuxer gone.
- Closing the window in the middle of a reader's work, six kinds: the program ends.
- **Battery:** paused, with words or a picture on: 0 wake-ups, 0 ms, both apps. Playing with words: 322 wake-ups and 44 ms a second, released 365 and 49; off: 317 and 40, released 372 and 45; the Blu-ray film: 96 and 14, released 123 and 15.
- Hardware decoding and the direct way are kept: `vavp8dec`, `waylandsink`, `memory:VAMemory`, as released.
- **Films made by ffmpeg** rather than by the builder's own code: PGS and VobSub in .mkv, VobSub in .mp4 and .vob, DVB in .ts whose clock begins at 50,000 s and where it starts anew: right times. For .ts checked against the clock in the film, for the others only against the times ffmpeg names.
- Places: Blu-ray for a wide film, DVD, television, .idx, .sup, .vob with .IFO; light at 1366x768; dark at 1920x1080 and 125 %, full screen and 360 px wide: whole, above the controls.
- The builder's tests: 71 passed.

## Not in the app, so not tried
Speed, subtitle delay, settings for size and look, repeat, playlists, the next film, chapters, addresses (it only takes files; so there is no second reader of a stream).

## Not proved
A real Blu-ray, DVD or recording; the Chromebook; a slow disk or share; a film still being downloaded; a real hour (the random use took some four minutes); how colours that change within a line look; DVDs of 4:3 whose black bars were cut off (picsub.canvas_rect takes them for 16:9, from the code).

## Mended by the builder (27 December 2026)
Each with a test that was seen to fail without the mend, but for 5 and 8, which were looked at on a desk (their tests only read the code).
| | | |
|---|---|---|
| 1 | d8d5ec97 | The look back lets go of its handlers, and nothing it keeps leads to a pad; the list of a .vob's streams did the same. Open files counted over 36 jumps in four kinds of film, and over 24 in the app: 27 before, 27 after |
| 2 | 5bc7778c | A place without anything gives the word back; after 50 one after the other the file is given up; closing ends it at once |
| 3 | be79b844 | Words stand until their own end, one below the other, also after a jump, for which a .mkv is now always read back (about 10 MB of a full HD film). Six lines at the foot and three at the top at most |
| 4 | be79b844 | Drawings are left out. What has a place of its own, or stands high by its style, is a sign and goes to the top; what is said stays whole at the foot. The same for tracks inside a film: `.ass` is taken as it is now, not through GStreamer's reader. A sign is not at its very place in the picture: that would need its size and turn too |
| 5 | e72f0005 | The shape is followed in the middle of the film (a made .ts, 4:3 then 16:9) |
| 6 | 5bc7778c | Five bytes a pixel, ready or not |
| 7 | 9984af68 | Gone |
| 8 | e72f0005 | "No subtitles can be read in NAME", or that the .sub is not there; the file leaves the menu and the film's own subtitles come back |
| 9 | 5bc7778c | Reading asks whether it is still wanted, and is done once for the menu and the film; a .sub of 140 MB without .idx takes 0.25 s (it was read in steps of 8 KB). The packet of tiny television objects: below 0.3 s on the laptop, 1.6 before |
| 10 | be79b844 | The letters are guessed from the text, the same way for every file with words: Cyrillic (two), Greek, Hebrew, Arabic, Thai, Chinese (two), Japanese (two), Korean, central European, Turkish, western; UTF-16 without its mark. A guess: very short files, and Hungarian's two long letters, may come out wrong |

Of what was so in the released app: `{\an8}` stands at the top, a bare "&" is one, Windows-1251, -1253 and the dash of -1252 are right, a pipe called film.sub is passed over. **WebVTT inside .webm and .mkv shows now** (D_WEBVTT/SUBTITLES as ffmpeg writes it, S_TEXT/WEBVTT as mkvmerge does;
films made by both looked at): GStreamer's demuxer calls it "unknown" and playbin lets it fall, so the track gets the name of plain words before playbin sees it (`substream.name_tracks`; DVB pictures in .mkv the same way). `.vtt` files are read by ourselves:
who speaks, classes and times are left out, `line:` near the top goes to the top. **A jump reads the seconds before it only when the jumping has stopped** (0.7 s after the last of several), and a look that is under way ends at the next jump: eight quick jumps, two looks.
The test by ffmpeg itself is passed over in the tests' container, which has none; it was run in one that has. **Stays:** the first picture of ffmpeg's .vob after a paused start (not looked into).

## Second look (27 December 2026, at 168d5844)
By the auditor of the first look, with the same reproductions, not from the commit messages; the released app beside it again. **All ten hold, 3 not for .srt files beside a film (13). 11 and 12 are worse than the released app and should be mended before the release.**

| | | |
|---|---|---|
| 1 | holds | 600 looks back in a row: 4 open files before and after; .vob, .ass, .webm, .m2ts too. In the app 600 jumps through four kinds of film, 501 of them read back: 35 before, 35 after |
| 2 | holds | The same .idx: 0.3 s of work, then none; paused 0 ms a second |
| 3 | holds in .mkv, .webm, .ass, .vtt | 5 to 9 s with 6 to 7 s inside: both, then the long one again, also after jumps to 8 and 6.5 s. Not in .srt beside a film: 13 |
| 4 | holds | Drawing left out, the sentence stays, the sign is at the top; beside a film and inside one |
| 5 | holds | 1.333, then 1.778 in the same recording |
| 6 | holds | 10 MB after 20 pictures (-155 before) |
| 8 | holds | Said for a lonely .idx, a damaged .srt and the .idx of 2; the film's own come back. But see 16 |
| 9 | holds | The packet of tiny objects 0.01 s. A .sub of 286 MB in packets of 20 bytes still takes 20 s, but ends when nobody wants it |
| 10 | holds | Nine of ten small files right; two Chinese signs alone came out Korean |

### New
| | How bad | What |
|---|---|---|
| 11 | medium, **worse than released** | **English files with "¶¶", "––" or "……" get Korean signs**: "¶¶ la la la ¶¶" is shown as "떰 la la la 떰". Also in a whole film of 1,200 lines, when these are its only letters beyond ASCII; with some curly quotes and an "é" it was right. Also "Dov’è" alone in a file. Cause: subwords.py:41, `_asian` believes even one pair. Mend: Korean, Chinese and Japanese only with some ten *different* pairs, or when most of the words are of them; pairs of twice the same byte do not count. Icelandic of six lines became Turkish ("Þ" as "Ş"); a longer text was not tried |
| 12 | low to medium, **worse than released** | **Ordinary .srt files whose lines overlap a little flash**: end 3.08 s, next beginning 3.00 s: for 80 ms both lines stand, then the lower one drops. The released app simply changed the line. Files like that are common. Cause: `Timeline.at` in picsub.py. Mend: a line that goes less than about 0.25 s into the next one ends where that begins |
| 13 | low, as released | **In a .srt beside a film, a line that begins and ends inside another never comes** (1 to 9 s, 2 to 3 s, 4 to 5 s: only the first). GStreamer's reader drops it before we see it. Mend: read .srt ourselves, as .vtt is now |
| 14 | low, slow disks | **A look back that runs out of its 3 s is taken as whole**: a picture whose end was not read yet is put up, and stays until the next. With the time cut to 0.02 to 0.035 s, about one in six looks at a .m2ts said "on" for what had ended half a second before; once so with the full 3 s, on a busy laptop. Cause: substream.py:394. Mend: None when the time ran out before the end |
| 15 | low | Karaoke with an event for each letter (common in openings) stands as a column of the last three letters at the top. Mend: leave out signs of one or two letters when several are on |
| 16 | low | One damaged language of an .idx takes the whole file out of the menu, the good language too (kite-video:680). Mend: only that language |
| 17 | low, seldom | `Timeline.forget` stops at a line that is on for minutes: with a sign of 590 s and 12 short ones a second the 4,096 places are full after 342 s and the next lines are lost. Tried with the timeline alone, not with a film. Mend: forget each line that is over, not only the first ones |
| 18 | low, as released | A .vtt cue with tabs around its times is lost; names such as `&eacute;` are shown as they are |

### Held
- **Ordinary words against the released app:** .srt beside a film, text in .mkv and .mp4, sound only: the same lines within 0.05 s, but for lines that are on together (more is shown now) and "&", which no longer shows tags.
- **After ONE jump a line that has to be read back comes after 0.27 to 0.30 s, as released.** A second jump within 0.7 s of the first: 0.73 s, released 0.28; that is the price of reading less.
- WebVTT in .webm and .mkv: right lines and times, also nested. In a .vtt: title, STYLE, REGION, NOTE, names of cues, hours missing, `line:`, who speaks, classes, times within a line.
- .ass: slanted, karaoke within a line, remarks, two speakers, a sign that moves 24 times a second (one steady line). 20,000 signs: read in 0.5 s; playing with 20 changes a second 203 ms a second, 28 without subtitles.
- Letters: 25 of 29 languages right in a file of three to seven lines; wrong were Icelandic, Estonian, Hungarian and Romanian. All others in Windows-1252 right.
- Paused: 0 ms and 0 wake-ups (words, signs, DVD). 1,000 random actions, 38 films, among them another film while one is read: always an answer, no traceback, 18 threads, 35 open files.
- Tests: 126 passed, 2 passed over (no ffmpeg here).

## The second look's 11 to 18 and 3, mended by the builder (8d3d91dc)
Each with a test that was seen to fail without the mend; 16 was also looked at on a desk (its test only reads the code).
| | |
|---|---|
| 11 | An encoding of two bytes a letter needs ten different signs that are a good part of the text (or a text of hardly anything else), and a seventh of them must be the language's commonest; the same byte twice is no sign. Greek, Cyrillic and the like need whole words of high bytes. 29 made-up files in 17 kinds of letters, each short, long and (Latin ones) with 20 plain lines more: all right, Icelandic, Estonian, Hungarian and Romanian too |
| 12 | A line that goes less than 0.25 s into the next one ends where that begins. Lines around others and lines said together stay |
| 13, 3 | `.srt` is read by ourselves (`subwords.subrip`): lines inside others come, blank lines within one and missing numbers too. GStreamer reads only the other kinds, and an .srt in which nothing was found |
| 14 | A look back that ran out of its time says nothing |
| 15 | Pieces of at most four letters with a place of their own are left out when several come within three seconds; one or two short signs stay |
| 16 | Only the language that cannot be read leaves the menu, and is named |
| 17 | Every line that is over is forgotten, not only the first ones |
| 18 | Tabs around the times; `&eacute;` and all other names are letters, in .srt too |

Still a guess: a file of a few words, and Cyrillic that is hardly any words ("la la").
