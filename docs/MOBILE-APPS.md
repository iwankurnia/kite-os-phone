# The phone's media and tool apps

Files, Camera, Music, Video, Preview, Notes, Text Editor, Terminal, Calculator, Screenshot, Sound Recorder, Font
Viewer, and what Paint says. Rules: `PHONE-UX.md`; parts and pictures: `MOBILE-KIT.md`; pausing: `BACKGROUND.md`.
Everything below was built and tested in GitHub Actions; **nothing has run on the phone.** What only the phone can
show is listed at the end.

## How it is made

They are KiteOS's own apps. What a file, a photo, a notebook or a recording is, and everything done with it, stays in
their code; only the screens are new, in `kiteos/src/packages/kite-mobile/usr/lib/kite/mobile/kitemedia/`.

- An app asks `common.phone("notes")` and gets that module on a phone, `None` on a laptop: there nothing changes.
- **Its window class is kept** where it knows much (Camera, Video, Preview, Notes, Text Editor, Terminal, Recorder,
  Screenshot, Font Viewer): the building of the widgets went into `_build()`, and the phone's class inherits all else
  (`form.py`). Files, Music and Calculator have windows of their own over the same modules without GTK.
- `media.css` has only what the kit lacks, `space.py` the kit's distances by what they are for. No screen has a number.

| Part | What for |
|---|---|
| `longlist.py` | rows, photos and tiles by the thousand: a widget only for what is in sight, each draws itself |
| `pictures.py` | thumbnails on one worker, the last asked for first, what has scrolled away is left out; 24 MB kept |
| `under.py` | camera and film **under** the window: the decoder's picture goes to the compositor, GTK never copies it |
| `photo.py` | a photo as a texture there: a swipe or pinch sends its new place, nothing is drawn |
| `paper.py` | the pages of a notebook there, but only while they move; at rest, and so for all writing, they are in the window |
| `kept.py` | what an app did, for the case that it is ended; `unsaved()` tells the phone to end it last |
| `away.py` | to the trash from any app; where that cannot be (no trash, a full storage) it asks before it deletes for good |
| `share.py`, `kiteapps/place.py` | `kite-share FILE...` and `kite-share --text WORDS` (the shell's sheet); a photo or film that says where it was taken is asked about first, and can go without; one kind for the laptop and the phone (JPEG, HEIC, AVIF, PNG, WebP, TIFF, RAW, MP4, MOV) |
| `plug.py` | pulled-out headphones pause what plays |
| `pick.py` | photos of the phone to choose from, and Camera for another app (`kite-camera --for`): the browser uses both |
| `form.Sight` | is this app what one looks at, its own sheets and choosers included |
| `parts.on_night` | dark glass in both looks, for what lies on black: Camera, a photo, a film |

## The apps, and what was decided

**Files.** Three tabs: Home (storages, folders, recent), Browse, Shares. A long press chooses; copying and moving is
*carrying*: choose, go to the place, "Copy here". Chips (Recent, Photos, Downloads) stand on Browse's first page only: in a
folder they would be a second way of going. One window. A copy goes on without Files (progress and Stop in the shade), looks
for room before the first byte (200 MB of the phone's own stay free), writes everything out before it says done, and ends with one
sentence when the card was pulled out. Moving deletes a source only when its copy is on the card itself. After a power cut Home
offers to go on (`files/journal.py`) and reads what seems to be there already. Delete goes to the trash at once, with Undo; where a
drive has none it asks.

**Camera.** Five places in the bar, always the same: last photo, timer, shutter in the exact middle, other camera, and the light for
a photo or the microphone for a video. A video goes on behind another app; the shade says so and has its Stop; the lock ends it. The sensor's whole 4:3 picture at 2304 x 1728 all the time; the photo is the next picture of that stream, so
there is no shutter delay and no 16-megapixel mode. Tap to focus searches the sharpest place itself, because libcamera's
software pipeline has no autofocus (`lens.py`). Video: the chip's encoder when it is there, else 1280 on the long side with
the processor. The light goes through logind. Another app in front switches the camera off after 2.5 s.
Missing, busy or broken cameras are said in words.

**QR codes** (`kiteqr/`). While a photo could be taken, Camera looks for one and says in a chip over Photo and Video what it is: a site by its host, a Wi-Fi network, a person, a number, a text, a payment. A tap shows what is in
it, and what can be done: Open, Join, Add to contacts, Open in Phone or Messages, Copy. **Nothing happens by itself**; addresses that are not http, network codes and keys for sign-in codes are never opened, a payment (QRIS and its like) is words only.
Preview has "Read a QR code in it" in a photo's menu. The other way round, a contact and the Wi-Fi network one is on can be shown as a code; the network's has its password in it, and says so.
- **ZXing and libqrencode**, by their C interfaces: GStreamer's plug-ins bring both to every KiteOS, nothing new is installed. (Not zbar: orphaned in Debian since 2025, and its QR reader had two overflows in 2023.)
- **Cost:** nothing unless the viewfinder is live, in Photo, in front. Then at most three looks a second, on every second point of the picture, in a thread of its own, and a rest of eight times what a look took: an eighth of one core at most.
  `tests/media/test_qr.py` holds it to that. What a look takes on the A8's cores is for the phone to tell.

**Music.** Songs, Albums, Artists, Queue and a small player over the tabs. Closed while it plays, it plays on. A long first look through the folders shows what it has every eight seconds. Its own
volume is fixed at 100 %: a phone has one. Sleep timer; the lock screen and shade use MPRIS. **Video** turns the picture with a
button (the phone may be locked upright), asks before it opens a list of addresses that is called like a film, has 10-second taps at the sides, light and loudness by a finger up and down, and
can go on as sound when one leaves it (off at first).

**Preview.** Photos by month, the folders in Pictures as albums over them; swipe, pinch, two taps to zoom; edits (crop, free or in a shape, turn, level, adjust, filters, drawing) with undo;
PDF with find, marks, pages. A slide show is left out: that is for a screen people sit in front of. While a photo is edited
the laptop's drawing is used, because it changes with each stroke. Edits are on the disk a second later and are offered again
when the app was ended before they were saved; those of a PDF with a password lie there closed with that password (`sealed.py`).
Two taps make a photo and a PDF's page larger where they were, and small again.

**Notes.** A finger scrolls, two zoom, a pen writes at once. A tool that was tapped is in the hand, and then a finger writes
until Done. This phone has no pen, so without a tool in the hand nothing could be drawn by mistake while reading. New
notebooks are A5: on A4 a finger writes too large. Typed words are on the disk a second after the first one that is not there,
a line a second after it was drawn, every three while one writes on; another thread waits for the disk. While pages move they lie under the window
(`paper.py`): one is drawn small first and sharp when there is time, the three around are there already, 44 MB of pictures at most but for what is
in sight. A long notebook is not read whole to be opened, and what is far away leaves the memory. **Sync** is set up on a page of its own (`notesync.py`):
address, name and access token; the repository is fetched beside the old folder and the notebooks move into it. The token lies in
`~/.config/kite/notes-git`, readable for its owner only.

**Text Editor.** Nothing asks to be saved: what is not saved is a draft and is there again. Files over 20 MB, or with a line of more
than 200,000 letters, are not opened: GTK would stand still. Undo, redo, indent and find over
the keyboard. **Terminal** has the keys a phone's keyboard lacks, in two rows of six (48 high; eight in one row would be 41
wide). A command that works keeps the phone awake with another app in front; ssh or vim that waits does not.

**Calculator** as drawn; gaps of 8, so four keys are exactly 76 wide at 360. **Screenshot** saves at once and films the
screen (720 wide, 20 a second), in pieces that a power cut only shortens, made one MP4 at the end; no area or window to choose, Preview crops. **Sound Recorder**: the red button in the middle
of the foot; paused, it lets go of the microphone, and the sign in the status bar goes out. **Font Viewer**: a list and one font. **Paint** says that it is made for a bigger screen and opens Notes or
Preview: its ribbon and tools would have needed a new app, which those two already are. So it is neither in Start nor under "Open
with" and "Share" (`kitemobile.LEFT_OUT`).

**Every function of these apps**, how it was tried and what came of it: [functions/apps.md](functions/apps.md).

**A field that appears with its bar gets the focus 80 ms later** (`form.focus_soon`). Focused in the same moment, the keyboard
came while the window was being laid out, and the window kept its height under it: `text-find` in three runs of three,
`preview-pdf-find` in one of three; with the pause in none of three each (run 51674263975). The kit's track has since given slow
apps more time for their new size (af74ee13), which is the other half.

## For the other tracks

- **Shell:** volume key = shutter: when the app in front has an action `shutter`, activate it instead of the volume
  (`org.kiteos.Camera`, `org.gtk.Actions`). An icon `kite-torch-symbolic` is used when it is there.
- **Background:** these hold the phone with `kiteapps.awake.Work`: copies, a video that is recorded (Camera, Screenshot), a command
  that works. Sound in or out is a reason by itself.
- **Image:** kite-mobile now needs `gstreamer1.0-libcamera`, `gstreamer1.0-pipewire`, `libarchive-tools`.

## Tested

- `tests/media` (workflow "Phone apps"): names, sums, copies cut off between any two steps, a card pulled out, no room,
  drafts, typed notes and merges, the lens search, layouts.
- `tests/mobile/screens`, groups `files`, `media`, `tools`: every screen in light and dark, most at 160 % text, lying down, with
  the keyboard where there is a field. Each was looked at; the drawings gave parts, order and measures.
- `tests/mobile/does_apps.py` (`tools/local run OUT --does`): some forty things done by touch, and their effect looked at where it is:
  the file, the clipboard, the bus, the program that was started.
- `tests/mobile/apps.py`: start, memory, idle; the table below.

**Measured** (run 51666416927, 25 December 2026; a server's arm64 core drawing in software: to compare with each other. Our
guess for the A8: four times as long on its large cores, eight on the small ones):

| App | First frame | Memory (own) | Processor in 10 s of rest |
|---|---|---|---|
| Files | 125 ms | 72 MB (62) | 0 ms |
| Camera (test picture) | 115 ms | 84 MB (73) | 370 ms |
| Music | 138 ms | 96 MB (87) | 0 ms |
| Video, list | 132 ms | 79 MB (69) | 0 ms |
| Video, playing | 122 ms | 84 MB (74) | 80 ms |
| Preview, photos | 151 ms | 88 MB (78) | 0 ms |
| Preview, one photo | 149 ms | 84 MB (70) | 0 ms |
| Preview, PDF | 154 ms | 103 MB (93) | 0 ms |
| Notes | 149 ms | 87 MB (77) | 0 ms |
| Calculator | 106 ms | 66 MB (57) | 10 ms |
| Text Editor | 151 ms | 72 MB (62) | 0 ms |
| Terminal | 124 ms | 74 MB (63) | 0 ms |
| Screenshot | 171 ms | 67 MB (57) | 0 ms |
| Sound Recorder | 117 ms | 68 MB (58) | 0 ms |
| Font Viewer | 109 ms | 66 MB (56) | 0 ms |
| Paint | 102 ms | 65 MB (56) | 0 ms |
| Files, 10,000 files | 126 ms | 88 MB (78) | 0 ms |

Most of each is Python, GTK and the kit: an empty page has 65 MB. Two apps in one process share that; KiteOS's `kite-apphost`
does it for Files, Calculator, Text Editor, Screenshot, Recorder and Font Viewer, here each was started alone.

A fling through 10,000 files: 112 frames, median 3.1 ms, the longest 12.0 ms, none late; 100 MB afterwards.

## Only the phone can tell

- Whether the cameras come up at all, their colours and speed, the lens motor, the light.
- Whether decoder, compositor and `waylandsink` agree on a picture format without a copy; frames a second of film,
  viewfinder, swipe and pinch.
- Scrolling 10,000 files, a notebook page and a PDF at 60 pictures a second on slow cores.
- Pen events (this phone has none), Bluetooth and jack, a real SD card, OTG sticks and their power.
- Recording the screen beside the app that is filmed.

## Known gaps

- Edits of a PDF into which another one was put are in memory until saved.
- Places that a film has as a track of its own (action cameras, drones) are not taken out; Share says so and asks.
- Handwriting is not searched. No RAW, no portrait or night mode, no panorama.
