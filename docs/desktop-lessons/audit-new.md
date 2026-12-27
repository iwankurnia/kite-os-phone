# From the audit of 27 December 2026 (`handover/audit-new.md`)

Each was looked up in kite-os's own source on that day. All are mended here in files both share, so a merge the other way brings them; each has a test there.

## A pull that comes in while Notes saves
- **What:** Notes writes `notebook.json`, the list of pages, with every save, without a look at whether git has brought another one a moment before. The other computer's new pages are gone from it then; worse, the password it has just put on:
  without what that file says about it nobody ever opens the encrypted pages again.
- **Evidence:** `tests/notes/test_saving.py`, `test_a_page_another_computer_added_stays`, `test_a_password_put_on_by_another_computer_is_not_written_away`; red before.
- **In kite-os today:** `kitenotes/model.py`, `save_notebook`, writes whatever stands there. Its saves are rarer than the phone's.
- **Change:** kite-notes, small (`own_mark`, `_news_first`, `write_text(seen=)`).

## Half a file that counts as whole
- **What:** a drive that goes, or a network folder that is cut off, can answer "that was all" in the middle of a file. Files took the half for the copy, and a move deleted the source.
- **In kite-os today:** `kitefiles/engine.py`, `_copy_file`, compares no size.
- **Change:** kite-shell, three lines.

## Back from the trash to another drive
- **What:** "Restore" of something whose folder is on another drive by now fails, and leaves a second copy in the trash that nobody sees.
- **In kite-os today:** `kitefiles/trash.py`, `restore`: the copy is made in the trash's own folder and then renamed across drives, which no kernel does.
- **Change:** kite-shell, small.

## App Centre's box for the administrator's password
- **What:** it does not say that it is one, so an on-screen keyboard may offer and learn words there.
- **In kite-os today:** `kite-app-centre`, `askpass`. **Change:** kite-storage, one word (`input_purpose`).

## Git's merge over a page that Notes has just saved
- **What:** `git merge` looks at a page, runs `kite-notes-merge`, and then writes the page, whatever was saved there in between. The stroke is gone from the file, and Notes' next save takes that for the other computer's wish.
- **Evidence:** `tests/notes/test_storm.py`, two clones and real git: 14 of 80 strokes gone without the turns.
- **In kite-os today:** `kitenotes/sync.py`, `pull`, merges with nothing held against the window. **Change:** kite-notes, small (`sync.Files`); it needs `write_text(seen=, guard=)` of the first lesson.
