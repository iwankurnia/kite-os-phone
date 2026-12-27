# What the apps offer, and whether it does it
Files, Camera, Music, Video, Preview, Notes, Text Editor, Terminal, Calculator, Screenshot, Sound Recorder, Font Viewer, Paint, the file chooser, sharing, App Centre.
From the code and the pictures, 26 December 2026. **does** = `tests/mobile/does_apps.py` (by touch, then the file, the bus or the program that was started); **screen** = a
picture in `tests/mobile/screens`, which shows the page and not its effect; **unit** = pytest; **read** = the line that has the effect. "K" is `kite-mobile/usr/lib/kite/mobile`.
None of this has run on the phone.

## Files
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Home | Storage: how full; phone, card, stick, camera; a tap opens it | screen files-home, files-card; read K/kitemedia/files/drives.py:80 | statvfs; page of the folder | ok; a real card: only the phone |
| Home | A card's menu: Open, Take out safely, Format, Check | **used** (cards): busy, taken out, FAT32, exFAT, ext4, damaged and repaired | GVfs eject; UDisks | **mended**: Format, Check and Repair did nothing at all; taking out ended with an error; the form was higher than the screen |
| Home | A locked stick asks for its password | **used** (cards): wrong and right password | Gio.MountOperation's reply | only the phone |
| Home | Folder tiles, and what was kept on Home | does: a folder is kept on Home | `~/.config/gtk-3.0/bookmarks` | ok |
| Home | Recent: a tap opens; All recent files | screen files-home; read window.py `all_recent` | Browse with Recent | ok |
| Home | Trash: how much is in it | screen; read data.py `trash_count` | page Trash | ok |
| Home | A copy that was cut short: Go on, Leave it | unit test_files.py; screen files-interrupted | the journal, the files | ok |
| Home, Browse | Search in the folder and all inside it | screen files-search | list of what was found | ok |
| Browse | Chips All, Recent, Photos, Downloads, and one for each card | screen files-browse, files-photos | another list | ok |
| A list | Tap: a folder, or the app for the file | does: a text opens in the editor | the program with the path | ok |
| A list | A file whose name has no ending | does: a text without an ending, too | the program with the path | mended (it said that no app opens it) |
| A list | A kind nobody opens (.ods, .docx, .epub, .apk) | does: what nobody opens leads to App Centre | App Centre is started | mended (a list with Phone, Messages, Firewall and others that cannot open it, without a next step) |
| A list | .zip, .7z, .rar, .tar.*: what is in it, Unpack here | screen; read window.py `ArchivePage`; unit test_audit.py | bsdtar, the new folder | ok |
| A list | An archive with a password | unit test_an_archive_with_a_password_says_so | the sentence | mended (seconds of a whole processor for each file inside, then a program's words); it says that Files cannot open such archives |
| A list | .deb, .flatpakref: App Centre asks | does: a package from a file | `kite-storage install --expect-sha256` | ok |
| A list | Long press: choose; choose all; Share, Copy, Move, Delete, More (archive, details) | screen files-choose; the same calls as in the menu below | see there | ok |
| A file's menu | Open with, "Always for this kind", Other apps, Look in App Centre | does; read launch.py `pick` | `mimeapps.list`, the program | mended (Paint was offered for photos and opens nothing) |
| A file's menu | Share | does: Share gives the file to the share sheet | kite-share with the path | ok |
| A file's menu | Unpack here; Make an archive | does: an archive is made | the .zip | ok |
| A file's menu | Copy, Move, then "Copy here", "Move here", "Do not" | does: copied, moved by carrying | the file, at its size | ok |
| A file's menu | Rename, with Undo | does: a file gets another name | the file | mended (all of the name was chosen with its ending: typing a new one lost ".md", and then no app opened the file) |
| A file's menu | Details: size, place, facts; Protected, Hidden | screen files-details; read window.py `protect`, `set_hidden` | mode bits; `.hidden` | ok |
| A file's menu | Move to the trash, Undo | does, both ways | `Trash/files`, `Trash/info` | ok |
| The same | on a full storage | unit test_offers.py: on a full storage a photo can still go | the file is gone after the question | mended (nothing could be deleted: the trash needs a note, and there was no room for it) |
| The same | where a drive has no trash | unit: no is no | question, then deleted for good | ok |
| A folder's menu | New folder | does | the folder | ok |
| A folder's menu | Paste what another app copied; Choose files; Details | read window.py `_more`; screen files-more | jobs.transfer | ok |
| A folder's menu | Open in Terminal | does | kite-terminal with the folder | ok |
| A folder's menu | Sort by (4), its order (2 each), List or Pictures, Hidden files | screen files-more; read `set_view` | `files-phone.json`, the next start | ok |
| Trash | Put back, Delete for good, Empty, several at once | does: the trash gives back; read window.py `TrashPage` | the file is where it was | ok |
| Shares | Add a network folder: `\\computer\folder` | **used** (shares): a wrong password, a file onto it, the computer switched off | GVfs mount, bookmark | mended: a refused password was asked for again without a word |
| Shares | `sftp://computer/folder` | **used** (shares) | GVfs starts `ssh` | mended (ssh was not in the image: every such address failed) |
| Shares | Open, Disconnect, Keep on this list, Take off this list with Undo | **used** (shares): Disconnect; the rest read `SharesPage` | GVfs, bookmarks | ok |
| Jobs | How far a copy is; Stop; goes on without the window, in the shade | unit test_apps.py; read jobs.py `_shade` | org.freedesktop.Notifications | ok |
| Jobs | Clash: contents together, both, skip, replace, for all | screen files-clash; unit | the engine's answer | ok |
| Jobs | No room; card pulled out | unit: no room is said, a card that was pulled out | one sentence, nothing half there | ok |
| All lists | Times in the form of the clock (12 or 24 hours) | unit: a clock with twelve hours | the words | mended (24 hours always, here and in Preview, Recorder, Notes) |

## Camera
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Shutter | Takes a photo | does: a photo is taken | `Pictures/Camera/*.jpg` | ok (test picture); the real one: only the phone |
| Shutter | Starts and ends a video | does: a video is recorded | `Videos/Camera/*.mp4` | ok (test picture) |
| Volume keys | Take the photo | does: action `shutter`; read K/phoneshell/app.py `shutter` | the photo | ok; the key itself: only the phone |
| Timer | Off, 3 s, 10 s; tap again: cancel | screen camera-timer | the number | ok |
| Other camera, light, microphone | Front and back; light for the photo, all the time for a video; sound on or off | screen camera-light, -light-video; read K/kitemedia/torch.py | logind SetBrightness; the pipeline | only the phone (both cameras, light, sound in a video) |
| A QR code before the lens | Says what it is in a chip over the modes; a tap: what is in it, and Open, Join, Add, Open in Phone or Messages, Copy. Nothing by itself; a payment is words only | pictures camera-code-*; does (three); `tests/media/test_qr.py` | xdg-open, NetworkManager, Contacts | new, 27 December; through a real lens: only the phone |
| Tap | Focuses there | unit: the lens ends where the picture is sharpest | lens position | only the phone |
| Last picture | Opens it; without one: Photos | read camera.py `open_last` | launch.open_files | ok |
| Settings | Picture size, Mirror, Keep them mirrored, Photos or Videos in Files | screen camera-settings; read kite-camera `prefs`, `open_folder` | camera.json; caps of the pipeline | mended (it said "Photos and videos: Pictures › Camera"; videos are in Videos › Camera) |
| Shade | A video that goes on behind another app: Stop and save | read camera.py `_tell_shade`, `_front` | notification's action | ok |
| No camera, in use, failed | Says so; Try again, Use the other one | screen camera-none, camera-busy | the words | ok |
| Full storage | "The photo could not be saved: ..." | read kite-camera:989 | words; no half file (`write_new`) | ok |

## Music
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Songs, Albums, Artists, Queue | Tap plays; Play, Shuffle | does: without that it goes on; screens music-* | MPRIS PlaybackStatus, Metadata | ok |
| A song's menu | Play next, Add to the queue, Take out of the queue, with Undo | read music.py `songs_menu`; screen music-queue | the queue in settings | ok |
| A song's menu | Go to the album, to the artist, Show in Files | read; screen music-album | page; Files | ok |
| A song's menu | Share; Move to the trash with Undo | does, both | kite-share; `Trash/files` | ok |
| Player | Slider, back, on, shuffle, repeat (3), Queue, More | screen music-player; read `PlayerPage` | GStreamer, MPRIS | ok |
| More | Folders with music: add, take off with Undo; Look for new songs | screen music-folders; read | settings, a new look | ok |
| More | Stop playing: 15, 30, 60 minutes | read `set_sleep` | app.pause() | ok |
| More | Stop playing: at the end of this song | does: music stops, with another app in front | MPRIS says Paused, the next song waits | mended (it never stopped once the screen was off or another app in front) |
| Closed | A song goes on, the shade's card is the remote | read kite-music `window_closing` | MPRIS | ok |
| Headphones out | Pause | unit test_apps.py plug; read plug.py | app.pause() | mended (not with a language other than English: the words of `pactl` were read); jack and Bluetooth: only the phone |
| No music | Folders with music | screen music-empty | page | ok |

## Video
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Videos | Tap plays, "Goes on at"; Open another file | screen video-list, video-play | playbin; video.json | ok |
| Menu | Play from the start, Share, Move to the trash with Undo | read video.py `menu` (same calls as in Music and Files) | kite-share, trash | ok |
| Player | Play, slider, 10 s back, 30 s on, two taps, sideways, light left, loudness right | screens video-*, again-video-*; read `_finger` | seek; kiteshell.media | ok; light and loudness: only the phone |
| Player | Subtitles (own, files, open one), audio track, turn the picture | screen; read `choose_subtitles`, `choose_audio` | playbin's properties | ok |
| More | Go on when you leave; Share | read `_front` | video.json, the next start | ok |
| Damaged, unknown | Says so; Go back | screen video-broken | words | ok |

## Preview
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Photos | By month; Open another file; long press: Share, Delete | screens preview-photos* | same calls as below | ok |
| A photo | Swipe, pinch, two taps, tap hides the bars | tests/mobile/behave.py; screens | the place of the picture | ok; two fingers and two taps: `preview-pinch*`, `preview-two-taps`, `preview-pdf-*` |
| A photo | Share, Delete with Undo | does, both | kite-share, `Trash/files` | mended (a photo that could not be deleted left the page as if it were gone) |
| A photo | Edit | screen preview-edit | tools | mended (on a damaged picture the button did nothing: it is grey) |
| Edit | Draw, Shapes (4), Text, Hide (2), Colour, line (3) | read kite-preview; kiteos/src/tests/shell | the saved picture | ok |
| Edit | Crop, Turn, Level, Adjust (5), Filters | does: a photo that was turned is saved turned | JPEG 1512 x 2016 | ok |
| Edit | Undo, Redo, Save; Save as a copy, Throw them away | does; screen preview-unsaved | the file | ok |
| Edit | Ended before it was saved: Go on, Throw them away | screens preview-kept, -kept-on | preview.json | ok |
| More | Open with | read launch.py `but` | the program | mended (offered Paint, and Preview itself) |
| More | Copy | read kite-preview `copy` | clipboard | ok |
| More | Save as another kind | does: a photo is saved as another kind | a PNG of 2016 x 1512 | mended (it asked for a name and never for the kind, and saved the same kind again) |
| More | Resize, Flip left to right | read kite-preview `resize_dialog`, `flip` | the picture | ok |
| More | Read a QR code in it: as in Camera; which one, if there are several | does; `tests/media/test_qr.py` | as in Camera | new, 27 December |
| More | Use as wallpaper | does | `desktop.json`, which the shell watches (phoneshell/look.py:81) | ok |
| Details | Name, folder, kind, size, camera | screen preview-details | page | ok |
| Kinds | JPEG, PNG, GIF, WebP, BMP, TIFF, SVG, ICO, PPM | unit: every kind that a launcher names | GdkPixbuf's readers in the image | ok |
| Kinds | AVIF, HEIC | unit: the image has the readers; `image/check-rootfs.sh` | | mended (the readers were missing; AVIF was promised, iPhones' photos had no app) |
| PDF | Find, Mark words (4), long press on a word, Go to a page, Turn, Take out, Save, Share, Details, password | screens preview-pdf*; read `PdfPage` | qpdf, the file | ok |

## Notes
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Library | New notebook: name, paper (4), size (2), cover (6) | does: a notebook is made | `Documents/Notes/*/notebook.json` | ok |
| Library | Import a PDF; Search | screen notes-empty, notes-search; read pdfimport.py | a notebook; hits | ok |
| A notebook's menu | Open, Rename, Paper and cover, Export, Delete with Undo | screen notes-library-menu; read notes.py | notebook.json; trash | ok |
| A notebook's menu | Encrypt, Change password, Remove password, Lock now | does: a notebook is encrypted; kiteos/src/tests/notes | notebook.json has "encryption" | mended words ("this computer") |
| Tools | Pen (4), highlighter, eraser (2), lasso, shapes (5), text (4 sizes, bold); width, colours; Pen only | screens notes-*; kiteos/src/tests/notes | page files | ok; Pen only shows where there is a pen: not on this phone |
| A choice | Colour, Copy, Duplicate, Cut, Delete; Paste by a long press | read kitenotes/window.py | page file | ok |
| Pages | All pages, Add, move, duplicate, delete with Undo, Paper of this page | screens notes-pages; read | notebook.json | ok |
| More | Insert a picture, Fit the page | read `insert_picture` | assets | ok |
| More | Share as a PDF | does | kite-share with the PDF | ok |
| More | Export: PDF or PNG, pages, quality | read dialogs.py `export_dialog` | the file | ok |
| More | Sync now | unit test_offers.py: sync is set up and the notebooks go along | the repository | ok; it is grey until sync is set up |
| Settings | Where notebooks are; sync on or off | screen notes-settings; read notesync.py | notes.json | mended (a laptop's window) |
| Settings | Set up sync: address, name, token | **used** (shares): a private repository behind a token, refused and right; what is drawn is on the server | the server's repository | mended (it said "clone a repository and choose that folder": nobody can on a phone); a real server: only the phone |
| Saving | A second and a half after the last stroke; full storage is said | read notes.py `_save_failed` | page file | ok |

## Text Editor, Terminal, Calculator
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Text | Save, Save as, New, Open, Close, files as chips | does: a text is saved | `Documents/*.txt` | ok |
| Text | What nobody saved is kept | does | the draft | ok |
| Text | Undo, Redo, Tab, Find, before, next, Replace, Replace all with Undo, Go to a line | screens text-* ; read text.py | the text | ok |
| Text | View: wrap, numbers, spaces, tab width (3), size, capitals | screen text-view; read `set_pref` | text settings, next start | ok |
| Text | Share: the file, or the words | read `share` | kite-share | ok |
| Terminal | 12 keys, held arrows, Ctrl and Alt for the next letter | unit test_apps.py `controlled`; screens terminal-* | bytes to the shell | ok |
| Terminal | Tabs, Copy (chosen, screen), Paste asks for several lines, Choose everything, Find, Keyboard, size, colours, Close | screens; read terminal.py | clipboard, settings | ok |
| Terminal | An address: Open, Copy | read `visit` | the browser | mended (an address without an app, such as mail, did nothing) |
| Terminal | A command goes on behind another app | unit; read `Busy` | org.kiteos.Power1 | ok |
| Calculator | 24 keys, long press on delete clears, Equals | does: a sum is remembered | calc.json | ok |
| Calculator | Copy the answer; History, a line of it, Clear with Undo | does: an answer is copied; screen calc-history | clipboard, calc.json | ok |

## Screenshot, Sound Recorder, Font Viewer, Paint
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Screenshot | Take one now, in 3, in 10 s | does: a screenshot is there at once | `Pictures/Screenshots` | ok |
| Screenshot | Share, Edit, Copy, Delete with Undo | does: goes to the trash; read | trash, Preview | ok |
| Screenshot | Video with sound (4), Pause, Stop; Stop in the shade; Play, In Files | read screenshot.py, screenrec.py; `wf-recorder` is in the image | `Videos` | only the phone (one minute with sound, stopped in the shade) |
| Recorder | Record, Pause, Stop and save, Throw it away | does: a sound is recorded | `Music/Recordings` | ok |
| Recorder | Microphone, Format (3), Quality (3) | screen recorder-format; read | recorder.json | ok; the microphones: only the phone |
| Recorder | Play, slider, 10 s, speed (5), Rename, In Files, Share, Delete with Undo | does: another name; screens | the file | ok |
| Recorder | Goes on behind another app; Stop and save in the shade | read `_tell_shade` | notification | ok |
| Font Viewer | Fonts of the phone; a font file: Install, Uninstall, Style | screens fonts*; read kite-fonts | `~/.local/share/fonts` | ok |
| Paint | Leads to Notes and Preview | screen paint | the two apps | mended: it is no longer in Start, "Open with" and "Share" (`kitemobile.LEFT_OUT`): an app whose only word is "not here" is an offer that does nothing, and both ways it names have an icon of their own. Called by name it still says so |

## The file chooser and sharing
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Chooser | Places, folders, a file, several, a folder, a name to save, New folder, Replace asks | does: saved text, saved PNG; screens app-chooser*; tests/mobile/test_system.py | the file | ok |
| Chooser | The person's folder | screen | its title | mended (it was called by the name of the account) |
| Chooser | Where a new text is saved | does: a text is saved | `Documents` | mended (Downloads) |
| Chooser | An empty folder to save in | read chooser.py | words | mended ("Nothing to choose in here" when saving) |
| Share | Apps that take the file, without the one that shares it | screen shell-share; read K/phoneshell/share.py `targets`, `send` | the app gets the address | mended (Paint, and Preview for a photo out of Preview) |
| Share | Copy | does: Copy puts a photo on the clipboard; Copy hands over other files as files | the clipboard, read by another program | mended (of a PDF, a song or several files only the path was copied, as words) |
| Share | Save to Files | does: Show in Files; unit: saved in Downloads | Files at the file; a copy in Downloads | mended (it saved nothing: it opened the folder. Now "Show in Files", and "Save in Downloads" for what only exists to be shared) |
| Share | Bluetooth | does | Settings with the file, BlueZ's obexd | mended (there was no way to send a photo to another phone); a real one: only the phone |
| Share | Print | does: Print asks which printer | `lp -d PRINTER FILE` | mended (it opened Preview, which cannot print); a real printer: only the phone |
| Share | A photo that says where it was taken: with or without the place | tests/media/test_audit.py | the copy | ok |

## App Centre
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Home | No list yet: Fetch it (about 10 MB); offline: Try again | screen bare-store; read phonestore.py `fetch_catalogue` | `kite-storage refresh`, Flathub's catalogue | ok; the first time: only the phone |
| Home | Search while there is no list | read `show_home` | the field is grey | mended (one could type and nothing happened) |
| Home | Fits a phone, All apps; For your phone; 12 categories | screens store-home, store-all, store-category | the lists | ok |
| Home | The list stays fresh | read `renew` | Flathub's catalogue once a day, not where it costs money | mended (it was fetched on the first day and never again) |
| Home | KiteOS extras: Notes, Firewall | read phonefit.py `EXTRAS` | the app opens | ok: both are in the image. If one were missing, it says that there is no release for phones yet |
| Search | Fits, and "May be too wide" | screen store-search | the lists | ok |
| An app | Install; Waiting for its turn (tap: taken back); how far | does.py: App Centre installs the app of the page | `kite-storage flatpak-install` | ok |
| An app | Offline, no room, costs money: said before | read `install` | the question | ok |
| An app | Open, App info, Uninstall asks | does.py: uninstalls, once it was asked | `kite-storage flatpak-remove` | ok |
| An app | Source: Debian or Flathub; pictures; facts | screen store-app; read | the steps | ok |
| An app | Move to the memory card, Bring back | tests/mobile/install.sh; **used** (cards): App Centre sets the card up, with the PIN | `kite-storage move` | only the phone (a card) |
| Jobs | One after another, go on without the window, notification at the end | tests/mobile/test_system.py | processes | ok |
| Jobs | Why it failed, in a sentence, and Try again | unit: words are asked for in English | the sentence | mended (with another language apt's and Flatpak's words were not understood: "Try again in a moment" for a full phone, and no progress) |
| Jobs | Another program installs just now | read `reason` | the sentence | ok |
| Installed | Search, Sort (2), sizes | screen store-installed | the list | ok |
| Storage | How full; Set up a card (as it is, or erased); folders on it; What takes the room | does.py: a card is erased and set up, and no other disk | `kite-storage setup` | ok; a real card: only the phone |
| Updates | Look for updates, Update, Update all | does.py, both | `kite-storage update`, `kite-update` | ok |
| Updates | Nobody has looked yet | read `lists_there` | the words | mended (a fresh phone said "Everything is up to date" without ever having looked) |
| A .deb | Asked with what it brings and removes; wrong processor; older; a part of KiteOS would go | does: only this very file is installed; read `open_file` | `--expect-sha256` | ok |
| A .deb | It needs something, and there is no list yet | read | the sentence | mended (it said that something is missing, not that the list is) |
| A .flatpakref, .flatpak | From Flathub or not; asks | read `ask_file` | `kite-storage flatpak-install` | ok |
| Flathub | Set up in the image | read kite-storage/DEBIAN/postinst:17; now `image/check-rootfs.sh` | `/var/lib/flatpak/repo/config` | ok, and checked in every image from now on |

## What is left, and why
- Messages takes no pictures (no MMS), so it is not among the targets for a photo.
- Office files have no app that fits a phone; Files says so and leads to App Centre.
- Sync with a repository over ssh is for who knows how to make a key in Terminal; the page says it.
- Paint is still in Settings > Apps, as an installed app with its rights.

## Calendar (27 December 2026)
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Month | the days with dots for events, holidays, birthdays, joint leave; a tap shows the day; sideways to the next month; Go to today | screens cal-month, cal-other | the list under it | ok |
| Coming up | the next four months, 80 entries at most | screens cal-next, cal-none | | ok |
| Add an event: name, day, hours, all day, repeat, reminder, place, note | | does: an event is written down | `calendar/mine.ics` | ok |
| An event: Edit, Share, Delete with Undo; of a repeated one this day, this and all after, or all | | does (changed, deleted for a day, brought back, shared); test_calendar | `mine.ics`, `kite-share` | ok |
| Reminders | at their minute, asleep or not; those missed with the phone off at the next start | does: its reminder has a timer; test_calendar (the timer, due, one word for two) | `kite-clock-calendar.timer` | phone: that it wakes, sounds and sleeps again |
| Search | name, place, note; what comes first | screen cal-search; test_calendar | | ok |
| A calendar file or an invitation: what is in it, then Add, Update or Remove | | does: an invitation is taken | `mine.ics` | ok |
| Holidays, joint leave, birthdays; Remind me | switches | does; test_calendar (18 and 8 days, as the decree counts) | `calendar.json` | ok; the next year's holidays come with an update |
| Share all my events | one file for the share sheet | read `MonthPage.share` | `kite-share` | ok |

## Weather (27 December 2026)
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Choose a place | found by its name; the time zone's city is offered | test_weather (places found); screen weather-find; the real server asked once by hand | `weather.json`, rounded to 0.1 degree | ok |
| Now, rain, 24 hours, 8 days, sun, wind | | screens weather-now, weather-old; test_weather | | ok |
| Pulled down, opened, come back to | asks again, not within 20 minutes unless pulled | test_weather, read `PlacePage.ask` | | ok |
| No network | what was known, and how old it is; without anything "Try again" | screen weather-old; test_weather (asking) | | ok |
| Places: another, Show on Home, Remove with Undo | | does (two) | `weather.json`, the cache | ok |
| Celsius, Fahrenheit | | test_weather (words) | `weather.json`, the line on Home | ok |
| The line on Home and the lock | brought up to date when one looks and it is three hours old | test_weather, test_calendar | `glance/weather.json` | ok; phone: over mobile data |
