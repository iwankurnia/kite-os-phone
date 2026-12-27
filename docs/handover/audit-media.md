# Hand-over: independent audit of the media and tool apps (`wip/audit-media`)

By somebody who did not write them. Method: `docs/AUDITS.md`; what the apps are: `docs/MOBILE-APPS.md`, `media.md`; what laptops have
too: `docs/desktop-lessons/apps.md`, 8. Tests: `tests/media/test_audit.py`, the screens `again-*`, `files-odd-names`, `camera-light*`,
`preview-kept*`.

Last runs, with main of 25 December (system apps, background, calls) merged in, all green at f32b15b4: Phone apps 51742373508,
Phone screens 51742373561, KiteOS tests 51742373538, Calls and texts 51742373545. Pictures were looked at in 51740066603, before that merge.

## Found and fixed
| | What | Consequence |
|---|---|---|
| high | A move to a card deleted each source as soon as its copy had been written, before the card had the copy's name | card pulled out, or battery empty, a moment later: both gone. Now the card is written out first (`engine._settle`) |
| high | Going on after a power cut took a file of the same length and time for whole | an empty shell of a photo on the card, and "Copied". Now both are read |
| high | Camera wrote a photo straight under its name, not to the disk; two in one second could take one name | half a photo, an empty one, or the first one lost. `common.write_new` |
| high | Pictures that say they are huge, a song's title such as "²", a file with one endless line | Files, Music or Text Editor ended or stood still, again at each start |
| high | What stands on several pages was destroyed with the first one: Find in Text Editor and Terminal, a second screenshot, Install in Font Viewer | seen, and dead. Freed when a page goes; the `again-*` screens look at it |
| high | A film opened a second time was dark, sound and words went on | the sink is made anew for each film (`video.py`), and told again where to draw (`under.py`) |
| medium | Archives fill the storage; names with `@` or `-C` in "Make an archive"; names that are no UTF-8 emptied a folder's list; line ends and direction marks in names | `archive.py`, `names.shown` |
| medium | A copy onto the phone was called done before it was on the disk, and could fill the last byte; Stop was shown as a fault | `files/jobs.py` |
| medium | Photos were shared with the place where they were taken, without a word | asked first, `place.py` |
| medium | Behind another app a video ended after two seconds, against the document; an open microphone or camera was not told in the shade; with a sheet open Home did not switch the camera off | `form.Sight`, `shade.Line`; the lock ends a video |
| medium | The light stayed on when Camera went from Video to Photo | |
| medium | Preview's edits lived in memory only; Text Editor and Preview wrote over what another app had written, and over protected files | kept and offered again, asked, refused |
| medium | Screenshot's own window was in the picture, half faded | waits 0.9 s |
| medium | A recording whose app was ended stayed in a hidden folder | `screenrec.rescue` |
| medium | Small pictures: 350 KB each as PNG (1.7 GB for 5,000 photos); one that was looked at too early never came | JPEG in a cache of our own, 8,000 at most; the time is looked at |
| medium | A first look through a large music folder showed nothing until its end and began anew each time | shows and keeps what it has |
| medium | "Undo" stood on the red button and on Camera's shutter for seven seconds | `form.snack_over_foot`, in every media app |
| low | Notebooks that name files outside their folder; passwords in network addresses; a paste whose line end runs it; a playlist called "film.mp4" opened from the list; `%` in a folder's name and Terminal; markup in the shade; songs without an album shared a cover | |
| use | Camera: five fixed places, last photo always there, dark glass on black in both looks; Preview: two bars of five; players on their side; every letter in Font Viewer; signs (Details, From the start, recordings), song numbers | |

## Left, and why
**All five mended on 27 December 2026: [media-rest.md](media-rest.md).**

- A screen recording that a power cut ends cannot be played: wf-recorder writes its index last. Matroska pieces would mend it at the price of
  a second pass over each video.
- PDFs with a password: edits in memory until saved, because they would lie on the disk in the open.
- The place is not looked for in HEIC, WebP, PNG and RAW.
- A playlist called like a film opens its addresses when somebody taps it.
- Paused, Sound Recorder keeps the microphone open (no click, no gap); the shade says "Recording is paused".

## For the kit
- `Frame._snack_height`: over a page's foot; `form.snack_over_foot` puts its own in place of it until the kit does it.
- A field that lies in a bar is destroyed with the bar: whoever puts it into the next one takes it out first.

## Only the phone can tell
Real card and stick (time that `syncfs` takes, pulled out in the middle), both cameras and the light, frames of film and viewfinder, start
times on the slow cores, whether a video goes on behind another app and ends with the lock, the length of the window's way out in Screenshot.
