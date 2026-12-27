# From the media and tools track

kite-os read at v2026.12.16. "Seen" means in this repository's tests or pictures; nothing was run on a laptop.

## 1. A copy that the power cut ended is never mentioned again

- **What:** the battery runs empty in the middle of a large copy or move. After the start, Files says nothing; half a
  file may lie in the target under a hidden name, and with a move nobody knows what has gone over already.
- **Evidence:** read in the source; the phone's journal has tests that end the process between any two steps
  (`tests/media/test_files.py`).
- **In kite-os today:** `kitefiles/engine.py` writes to `.kite-…` names and renames, which is right, but keeps no note of
  the job; leftovers are never cleaned.
- **Change:** kite-shell, small: `kitemedia/files/journal.py` here (200 lines, no GTK) and one card on Home with "Go
  on" and "Leave it". It writes one small file a copy.
- **Check:** copy a folder of 2 GB to a stick, hold the power button, start again.

## 2. "Copied" is said before a stick has the data

- **What:** the last few hundred megabytes of a copy to a slow USB stick are still in memory when Files says it is
  done. Who pulls it out then has broken files. The same with room: a copy that cannot fit fails at the end, not at once.
- **Evidence:** the engine calls `fsync` for no file and `syncfs` for no drive (read). Expected: worst with much memory
  and a slow stick.
- **Change:** kite-shell, small: `Guard` in `kitemedia/files/jobs.py` looks for room once the sizes are counted
  (`Job.ready` in the engine, already in our copy), writes out with `syncfs` before the last word, and ends a copy with
  one sentence when the stick was pulled out, where today each remaining file asks.
- **Check:** copy 1 GB to a stick and watch its light when "done" appears.

## 3. Words typed in Notes are lost in a power cut

- **What:** a stroke is on the disk 1.5 s after it was drawn, but a text box only when it is closed. Half an hour of
  typing in one box can go.
- **Evidence:** read (`canvas.py`, `finish_text`); fixed here with tests, in the shared code: `keep_text()` puts the words
  on the page a second after the last letter; undo still has one step. `model.write_text` also renamed without `fsync`:
  some file systems leave an empty page after a power cut.
- **Change:** kite-notes, small, both are in our copy (`kitenotes/canvas.py`, `model.py`).
- **Check:** type in a text box, wait two seconds, look into the page's JSON file.

## 4. The Text Editor asks, where it could remember

- **What:** closing with unsaved text asks for each file, and a crash or a power cut takes it all. Windows 11's Notepad
  and most editors keep it and show it again.
- **Change:** kite-shell, small: `kitemedia/text.py` keeps drafts two seconds after the last letter; its functions
  have no phone in them. The owner decides whether closing should still ask.

## 5. Photos are blurry in Preview on a screen scaled to 200 %

- **What:** a photo is read at 1.2 times its size on the screen in GTK's units, so with GTK's scale 2 or 3 it has only
  a part of the points the screen could show; zooming in is what makes it sharp.
- **Evidence:** seen on the phone at scale 3 before the change; on a laptop only where GTK's own scale is 2 (a 4K screen).
  At 125 % KiteOS scales in the compositor and nothing is wrong.
- **In kite-os today:** `kite-preview`, `decode_room` (a method in our copy) and `need_sharp` leave out
  `get_scale_factor()`.
- **Change:** kite-shell, a line in each; more memory for a photo on such screens.

## 6. A video goes through the processor three times on its way to the screen

- **What:** Video and Camera show pictures with GTK's sink: copied into a GTK picture, drawn into the window, sent to
  Wayfire. The phone gives the picture straight to the compositor (`waylandsink` on a surface of its own under the
  window), where the graphics chip scales it, and can show it without drawing at all.
- **Evidence:** works in the test pictures with software drawing. How much battery it saves on a laptop is **not**
  measured; expected to be clearly seen with 1080p60 and 4K.
- **Change:** kite-shell, medium: `kitemedia/under.py` (450 lines, ctypes, no new package) is written for any Wayland
  desktop; the control bar must then be see-through over a hole. Falls back to today's way by itself.
- **Check:** `powerstat` or the battery page for ten minutes of the same film, both ways.

## 7. Files starts other apps inside its own scope

- **What:** an app opened from Files counts as Files: Task Manager shows its memory there, and "End" on Files ends both.
- **In kite-os today:** `kitefiles/app.py` launches with `Gio.AppInfo`, while Start uses `kiteshell.appscope`.
- **Change:** kite-shell, small: the same call. On the phone it is needed: an app is paused by its scope.

## 8. What the independent audit found in the shared code (25 December 2026)

**Taken over in KiteOS 2026.12.17 and 2026.12.18** (kite-shell 2.1.87, kite-notes 1.1.4), partly in a better way, which our copy has since
its update to that release. The list stays as what was found in 2026.12.16. Still open there:

| What a laptop's owner would meet | File in kite-shell or kite-notes | Size |
|---|---|---|
| Words on a web page can look like Files' own list of cut files: "Paste" in Files then moves (not copies) the files they name | `kitefiles/clipboard.py`, `got_text` | one line |
| Preview puts a changed picture or PDF in the place of the only one before it is on the disk: a power cut can leave an empty file | `kite-preview`, `write_atomic` | two lines |
| Notes the same: page, notebook and attached picture without `fsync` | `kitenotes/model.py` | four lines |
| A screenshot is written straight under its name: a full disk leaves half of it | `kite-screenshot-app`, `save` | one line |
| One song whose file name is no UTF-8 ends Music's look through the folders (`file_uri` raises UnicodeEncodeError, only OSError is caught): the library is never complete. Such a name also stands as a title that GTK refuses | `kiteapps/music.py`, `file_uri`, `path_of_uri`, `title_from_name`, `make_track` | small |
| "Invalid argument" and "File too large" of a FAT card are not explained | `kitefiles/engine.py`, `_message` | two lines |
| Files does not keep the computer awake while it copies (background.md, 2) | `kitefiles/jobs.py` | three lines |
| GitHub's tests leave out all of Files' archives: bsdtar (`libarchive-tools`) is not among their tools | `.github/workflows/build-iso.yml` | one word |

| What a laptop's owner would meet | File in kite-shell | Size |
|---|---|---|
| Files moved to a card or stick are deleted at the source before the card has their names: a card pulled out right after "Moved" can lose them. One `syncfs` for each 64 files, then the sources go (fewer writes than one `fsync` for each file) | `kitefiles/engine.py` | small |
| A file that grows while it is moved (a download, a recording) loses what came after | `kitefiles/engine.py` | small |
| "Compress" fails or packs the wrong thing for names that begin with `@` (bsdtar reads an archive of that name) or `-C` | `kitefiles/archive.py` | small |
| An archive of a few KB fills the whole drive | `kitefiles/archive.py` | small |
| A PNG that says it is 60,000 across takes all memory as soon as its folder is opened | `kitefiles/thumbs.py`, `kite-preview` | small |
| A picture seen while it was still downloading never gets a thumbnail | `kitefiles/thumbs.py` | small |
| A name that is no UTF-8 (old cards, some zips): GTK refuses it and the folder stays empty. `names.shown()` is there; the laptop's window does not use it yet | `kitefiles/names.py` | medium |
| A song titled "²" (or a title of 5,000 figures) leaves Music without any list | `kiteapps/music.py` | one line |
| All songs without an album's name get the first one's cover | `kite-music`, `kiteapps/music.py` | small |
| A long first scan of the music starts again from nothing when Music is closed | `kite-music` | small |
| A photo of Camera is written straight under its name: half a photo on a full disk; two in one second can be one | `kite-camera`, `kiteapps/common.py` | small |
| Text Editor and Preview write over a file that is marked read-only | `kiteapps/textio.py`, `kite-preview` | small |
| Text Editor: "Reload" of a file that is gone forgets that the text was changed | `kite-text` | one line |
| A screen recording whose app was ended lies in a hidden folder for good | `kiteapps/screenrec.py` | small |
| A password typed into a network address (`smb://me:secret@nas`) goes into the bookmarks file | `kitefiles/names.py` | one line |
| A notebook from somebody else can name files outside its folder; encrypting it deletes them | `kitenotes/model.py` | small |

Not mended, only seen: Text Editor's `match_style` (Find's matches in a tint of the accent, A4-16) has never worked. A
`GtkSource.Style` made from Python reads back `background-set` False and colours nothing, so the scheme's own yellow is shown. It
can be read in both looks; the tint would need a style in the scheme's file.

Also worth it for laptops: Share could offer to leave out where a photo was taken (`kiteapps/place.py`, no GTK, no new package).

## 27 December 2026, in our copy of the laptops' code (handover/media-rest.md)
Changed in shared files, so a merge brings them, or they can be taken over one by one:
- **Notes, `kitenotes/canvas.py`:** a change draws its own part of the page again (rubbing out on a full page: all of it for each step until now); a line written zoomed far in has a layer of its
  own again (each step drew the whole line). `window.py`: another thread waits for the disk; who writes on and on is saved every three seconds (never, until a pause, before). `model.py`: a long notebook is opened
  without reading it.
- **`kiteapps/place.py`:** HEIC, AVIF, PNG, WebP, TIFF and RAW. **`common.is_a_list`:** Music went to the internet for a file that is a list of addresses when it looked through a folder.
- **`screenrec.py`:** Matroska pieces, so a power cut costs seconds; `common.safe_meanwhile` for Camera and Sound Recorder too. **`recorder.py`:** a pause lets go of the microphone.

## Smaller

- **A film that does not start:** when GL cannot draw the first picture, Video goes over to drawing with the processor, but
  opens the file again paused (`kite-video`, `_message`: `play=self.want_play` is still False then). One line, in our copy.
- `kiteapps/videodata.py` knew the graphics drivers of Intel and AMD only; ARM computers got software decoding. Added here.
- A file over 4 GB on a FAT stick fails with "File too large"; it now says why and what helps.
- Music and films go on through the speakers when headphones are pulled out. The phone pauses (`kitemedia/plug.py`, one
  waiting `pactl` while something plays); laptops usually do not: owner's taste.
- Music's clock ticks once a second while its window cannot be seen. `hidden()` can look at that.

## From the last audit, 26 December 2026 (functions/apps.md)
- **A full disk and the trash.** Deleting needs a few bytes for the note of where a file came from; with none left Files, Preview and the others only say that there is
  no space. Checked in our copy of kite-os (`kitefiles/trash.py`, `put`). The phone asks whether to delete for good (`kitemedia/away.py`, small, `kite-shell`). To check: fill a small
  ext4 stick as an ordinary user and delete from it.
- **AVIF is promised and cannot be read.** `kite-preview.desktop` and `mimeapps.list` name `image/avif`; no reader is in `live/config/package-lists`. `libavif-gdk-pixbuf` (71 KB) and
  `heif-gdk-pixbuf` (44 KB, photos of iPhones) are in Debian 13. To check: open one of each.
- **App Centre with another language.** What went wrong is found by looking for English words in the output of apt and Flatpak; the steps run in the person's language.
  `LC_ALL=C.UTF-8` for the step mends it (pkexec hands it on). To check: `LANG=de_DE.UTF-8`, a full disk.

## A zip with a password keeps a processor busy
- **What:** "Extract" on a locked zip asks `bsdtar`, which finds nobody to ask and tries an empty passphrase some 10,000 times for each file inside: eight seconds of a whole processor each on this laptop, then its own words.
- **Evidence:** measured on 26 December 2026 with a zip of one file (AES-256).
- **In kite-os today:** the same `kitefiles/archive.py`.
- **Change:** kite-shell, small: `--passphrase none` in the three commands (it is refused at once), and a sentence (`why()`). A field for the password would be the better answer, with the same option.
