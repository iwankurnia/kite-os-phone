# Audit: the apps (except Files and the launcher editor)

Worktree `~/Project/Personal/kite-os-wt/audit-apps`, branch `claude/audit-apps`. State of each app: **looked** (light, dark, text 1.25,
360 x 400, `desk check` / `long`), **used** (mouse, keyboard, awkward input, failures), **fluid**.

## Clock (done)

- An alarm did not ring with a full disk: the ring saved first. It rings; settings without room are kept in memory (`clockdata.spare_path`), and
  Clock says so in a banner.
- An alarm did not ring when the shell (its card) was not there or did not answer: the sound comes first, the card as soon as there is a shell, and
  again from a shell that was started again (before, nothing could stop the ring then).
- An alarm in the hour that summer time skips did not ring that day (a line of its own in the timer's file, `clockdata.skipped`).
- "Alarms cannot be set" was a yellow bar without its words.
- One long name made every card as wide as the window; cards ask for 16 letters now, the rest of the room is used.
- The small margins and digits for narrow windows never came (the window's allocation has the shadow in it).
- Adding a city: Escape did nothing. A timer of 0 seconds was thrown away without a word: Save is grey. Enter in a number saves.
- Space on Lap or Reset of the stopwatch started or paused it instead.
- An alarm or timer changed in the dialog while another one rang: the change was lost.
- Number boxes in dialogs had a ring round both + and −. Day letters on the accent's tint are 4.5 : 1. A switch is named by its alarm.

## Calculator (done)

- After "=", a number was put behind the answer (5 + 3 =, then 2: "82"). It begins a new sum; + − × ÷ go on with the answer.
- History: too narrow, too tall or cut, by chance; its size fits the answers now, and its first answer has the keyboard.
- π typed or pasted was "Unknown word"; 1,234.50 pasted was an error. + − × ÷ are 4.5 : 1 in light mode.

## Fonts (done)

- Several fonts with long names held the window at 468 px and more (the choice in the title bar). A caret blinked in the font's name.
- "Install" came back for a font that had just been uninstalled, and failed.

## Text Editor (done)

- Ctrl+S while a file was still being read wrote it empty. The page cannot be typed in, or saved, until the text is there.
- Unsaved text is kept 3 s after the last change (`kiteapps/drafts.py`) and offered again after a crash, a power cut or a sign-out. Closing asks as before.
- A file deleted by another program: "Saving will write it again" with a grey Save, and closing lost it. It counts as changed now.
- Find in a long text held the window up for seconds with each letter; it looks beside it now. "-1 matches", "1 matches". Matches are in the accent's tint.
- Opening a long text (8 MB) froze every window of the app for 5 to 13 s: slices of 200,000 letters, at most 0.15 s each.
- A character that Latin-1 has not: the file was written as UTF-8, the status line went on saying Latin-1.
- Switches in the menu of another window showed the old state. A broken text.json kept the app from opening.
- Not mended: one line of some 100,000 letters is slow to move in (GTK lays the whole line out).

## Terminal (done)

- The find bar could not be closed: neither × nor Escape hid it. "No matches" is said now.
- A new tab beside one whose folder had been deleted had no shell. A program that ended while "Close this tab?" was open: an error.
- Not mended: the strip of tabs shows only the symbol of the current tab at 360 px (kiteui.TitleTabs, shared).

## Video (done)

- A film that falls back from GL to drawing with the processor goes on as it was to begin: it plays, from where it was left.
- Subtitles, sound track and volume can be reached by keyboard, and the arrows and Escape work in their menus (they changed the volume).
- Many subtitle files made their menu taller than the window, long names wider: it scrolls, names are cut in the middle.
- Subtitle files are in the order 1, 2, 10. "Resource not found." and "Could not determine type of stream.": in words that say what it is. Names that are no UTF-8 play.

## Music (done)

- The clock ticked each second while the window was covered, minimised or on another desktop (`kiteapps/ticker.py`).
- 3,600 songs: 2.8 s to start, each letter in Search made all tiles of all albums and artists anew. Pages are filled when they are looked at,
  tiles bit by bit, lists ten times as fast, and the music folder's name is read once and not for each song.
- The list went back to its top when a song was added to the folder. Delete in the play queue lost its place after one song.
- The songs' menu (Play next, Add to queue) opens with the Menu key and Shift+F10. A folder without music says so. Clear is grey for an empty queue.
- Songs whose names are no UTF-8 stopped the library.

## Sound Recorder (done)

- Space did nothing at first, although Record has the focus. A recording that cannot be played says so (it looked paused).
- The list of recordings was made anew about once a second while one was recorded. A folder that cannot be made kept the window from opening; a
  full disk stopped a recording before it began, now GStreamer's own words come.

## Camera (done)

- The settings menu could not be used by keyboard since it scrolls (`kiteapps/menus.py`, shared with Video). Long camera names are cut in the middle.
- Photos are turned and mirrored beside the window (a 12 MP photo held it up). "Record sound" has one name for on and off.

## Screenshot (done)

- "Window": the windows were asked for when the window opened, held it up each time, and had moved when they were to be picked. Asked for when they
  are needed, beside the window. Copy does not hold the window up. A picture is whole on the disk before it has its name.
- With no other window open it said that the compositor was missing. The window grows with its page (Video, a note): the button was below the edge.

## Preview (reading, writing, names; looked)

- Sharp where GTK's scale is 2. Saving over a picture is on the disk before the old one goes; a link stays a link. Resizing to more than fits in the
  memory is refused. A name that is no UTF-8 no longer keeps its folder from opening. The note after exporting wraps.
- Left: saving and copying a photo render on the main loop (0.5 to 1 s at 12 MP).

## Paint (reading, writing, names; looked)

- A read-only picture was written over; it is refused, as in Preview. On the disk before the old one goes; a link stays a link.
- The ribbon's group names go in a low window (the shadow was counted as height). Long names in Recent are cut.

## Not checked, and why

- Video's way from GL to the processor, Preview at GTK scale 2, the clock put forward by summer time under a real systemd: by reading and tests only.
- Alarms through systemd's own timers (the desk has no user manager: the ring was started by hand). A real camera, a real microphone, printing.
- Recording the screen in Screenshot (only its pages were looked at); locked and changed PDFs in Preview.
- Drags and touch: only what the pointer can do in the desk.

## Proposals (the owner's taste)

- Text Editor: closing without the question, as Notepad does, now that unsaved text is kept. Screenshot: ask, or keep, when a picture was not saved.
- Clock: a switch that lets an alarm wake the laptop (WakeSystem=true). Music and Video: pause when headphones are pulled out.
- Video: the picture straight to the compositor (apps.md 6), measured first.
