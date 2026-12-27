# From the last audit of 27 December 2026 (`handover/audit-last.md`)

Each was looked up in kite-os's own source on that day. All are mended here in files both share; each has a test there.

## Notes that never sync again after they were ended while git worked
- **What:** a flat battery, a crash or a forced end while Notes commits, fetches, merges or pushes leaves git's locks (`index.lock`, `ORIG_HEAD.lock`, ...) or `MERGE_HEAD` behind. From then on nothing is saved to git or sent, with "another git program is
  busy in this folder" or "a git merge is in progress", until somebody deletes the files in a terminal. Git also does not wait for the disk by itself: after a power cut its objects can be empty.
- **Evidence:** commit, pull and push in a real clone, everything killed at a random moment, then Notes again: 73 of 140 never synced again; none of 210 now. `tests/notes/test_storm.py`, `test_notes_is_ended_while_git_works` and the two after it.
- **In kite-os today:** `kitenotes/sync.py` removes a lock only after a command it stopped itself; `BUSY_MARKERS` waits for a merge without asking whose it was.
- **Change:** kite-notes, small to medium: `Git._at_work`, `_after_a_cut`, `_half_files`, `_on_the_disk`, `core.fsync=all` (46 ms a commit on this laptop in place of 5, in the thread that syncs).
  Two gaps in it were closed a day later (`handover/audit-final.md`: a git that somebody runs meanwhile, a merge written over): take `sync.py` as it is now.

## Strokes a pull has just brought, written away by other paper or a password
- **What:** when a whole page is written as the window has it (its paper, putting a password on), pages git had merged a moment before, whose news had not reached the window, lost the other computer's strokes.
- **In kite-os today:** `kitenotes/window.py`, `set_page_pattern`, `encryption`. **Change:** kite-notes, small (`_news_first` looks at the pages, too); it builds on the lessons in `audit-new.md`.
