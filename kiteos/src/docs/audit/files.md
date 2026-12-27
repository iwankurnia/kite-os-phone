# Audit 2026-12-25: Files, the launcher editor, Task Manager

Branch `claude/audit-files`. Kept current at every commit.

## Task Manager

- Owner: "why does Task Manager not show the docker process", "put it under Machines". Containers were an anonymous row "conmon", what
  ran in them as another account was among the system's processes, a desktop in a container looked like this desktop. Now one row
  **Machines** (name and icon of the app; "Containers and virtual machines" without it) with the engines and helpers, and under it a row
  per container (its name, then its image, or its command) and per virtual machine, each with its processes. Found by cgroup, conmon's
  arguments and parents, so the account does not matter. The search finds it by "docker", "podman", a container's name.
- End task: a container ends through its engine (`podman stop -t 3`, so one that restarts by itself stays ended); a virtual machine is
  asked about (it is like pulling the plug); the whole row asks and names what stops. Helpers (conmon, pasta ...) cannot be ended alone.
- After a search every row stayed open: the rows are now open and closed as before it, and a search opens only the rows with a match.
- Reading /proc at each refresh takes half the time (no Python file objects; kernel threads are left after their first file).
- The list was empty for the first 2 s after opening. It is read at once now.
- Reading the processes held the window up for 0.1 s and more, every 2 s: it is done off the main loop, and rests while the window is
  minimised or covered (it is not drawn then).
- In a window made narrower, the last figure column took the room and the names were cut to a letter. Fixed; a cut name has a tooltip.
- Typing on Performance or Start-up apps searched a list that was not shown: it goes to Processes. Down goes from the search to the list.
- A start-up switch that could not be saved stayed as pressed, without a word: it goes back and says why. Switches and the drop-down
  have names for a screen reader.

## Files

- A long copy no longer ends in sleep: from 0.4 s on it holds kite-powerd's StayAwake ("Files", what it does; Settings > Battery shows it).
- "Copied" (and moved, extracted, compressed) is said of a stick, card or drive on a cable when the drive has everything; until then
  the card says "Writing the last of it to the drive. Leave it in until this is gone."
- What does not fit is not begun, with what it needs and what is free. Not when something there may be replaced or skipped.
- A file over 4 GB to a FAT32 drive is refused before the first byte, and says what helps (exFAT).
- A drive pulled out during a copy or move ends it with one sentence, not a question for each file; sources stay.
- An undone move that failed always said "input/output error": it says the real reason.
- Apps and terminals opened from Files get a scope of their own (kiteapps.common.launch_context, own_scope), as from Start.
- Cancel of Extract, Compress or Empty Trash showed an error box without a reason: it just stops.
- Files that come in or go while a big folder is shown sorted the whole folder again for each one: found by bisection, shown at most
  150 at a time, and once a second (not four times) from 1,000 files. Deleting many was as slow; one pass now.
- A folder that is deleted, renamed or whose drive goes while it is shown: the tab goes to what is left above it, or Home, and says so.
- Delete for ever that was stopped or failed inside the Trash lost where the things came from. One thing that cannot be deleted no
  longer keeps the rest of the Trash.
- With Caps Lock on, Ctrl+L, Ctrl+C, Ctrl+V and so on did nothing.
- "Undone" was said although nothing could be put back. "could not be restoreed".
- Compress counted the folder's size before its dialog opened (seconds for a big one): counted off the main loop. A name typed without
  .zip or .tar.gz gets it.
- A drop on the side bar now heeds Shift (move) and Ctrl (copy) as a drop on a folder does.
- **Opening the Trash (or an Undo note) made the window taller than the screen**, so that the buttons of its dialogs were under the
  taskbar: GTK makes a window as tall as its narrowest width would need, and the note's words had no least width. In a narrow window
  the note's buttons now go under its words.
- A long file name made Rename, Open with, Archive, Format and "Same name" up to twice as wide: they keep their width.
- The dates in an archive's list were cut off at the right by a long name.
- A folder that changes a lot is made again out of sight and swapped in whole, pictures and selection kept; its new files are read
  off the main loop; the next look waits four times as long as the last one took to show. A folder of 5,000 is laid out in two thirds
  of the time (a Python property of the icon cell is gone). Left: GTK's icon view lays out all items at once, about 0.4 s for 5,000.
- A closed Files window stayed in memory for good, with its files, and went on listening to the compositor. (shared: kiteui, mica.py)
- List cuts names in the middle, as Details does: the ending and the number stay in sight.
- Properties: drop-downs and fields have names for a screen reader. Partitions: the chosen one's frame is seen in dark mode.

## Launcher editor

Read whole and looked at (form and text, 360 x 400, 125 % text): the text had no name for a screen reader, nothing else.

## Not checked, and why

- With real things: a stick that is pulled out or full, a FAT32 stick, a phone, a network folder, an encrypted drive. The desk has no
  UDisks and no drives; tests stand in for them. Partitions, Format, Check and repair were read, not run.
- Task Manager with a real Docker engine or a real virtual machine (tests on a fake /proc only). Real Podman containers: seen with
  `--dump`, and a container of our own was ended with the command it uses. As administrator: read only.
- Touch, drag and drop with the hand, Undo of a move across drives.

## Proposals (for the owner)

1. **Interrupted copies.** A note of each copy or move (what, from where, to where, what is done) in ~/.local/state/kite, written before it
   starts and taken away at its end. After a power cut Files' Home shows one card: "Copying 214 items to STICK was interrupted", with
   Go on and Leave it (which also takes away the half file, `.NAME.kite-part-...`, that is never cleaned today). About 200 lines, one small
   write a copy. The phone project has it: kitemedia/files/journal.py, with tests that end the process between any two steps.
2. **Big folders in icon view.** GTK 3's icon view lays out every item at each change (0.4 s for 5,000 on the Fujitsu). A view of our
   own that only knows the rows on the screen would end that; large. Details does not have it.
3. Files' Undo knows one step. Explorer and Nautilus keep a list.
