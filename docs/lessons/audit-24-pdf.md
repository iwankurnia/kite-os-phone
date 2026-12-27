# Audit: forms, writing and signing in Preview (27 December 2026)

A fresh look at `git diff 8039e45d..40eb57dd` (branch claude/pdf-forms) by somebody who did not build it. Nothing was changed. Everything below was
**seen to happen**, unless it says "not proved". Paths: `kite-preview`, `pdfform.py`, `preview.py`, `formview.py`, `common.py` in
packages/kite-shell/usr/lib/kite/apps. "PDFs from formpdf" are those of tests/shell/formpdf.py. Tried on a desk (light 100 %, dark 125 %, 400 px wide,
keyboard, finger) and with qpdf 12.2, poppler 25.03. The branch's own 28 tests pass.

## Loses work

**1. On a full disk, Save puts an empty file in the PDF's place and says "Saved".**
- Reproduce: a PDF on a disk with 0 bytes free (`bwrap --dev-bind / / --size 4000000 --tmpfs /tmp/small ...`), fill in a field, or put words on it, or delete a page, Ctrl+S.
  The file is 0 bytes (4,096 with one block free), the window says "Saved" and is no longer "Edited"; with the window goes the last copy. With letters of our own
  (Japanese) it happens with 400,000 and 800,000 bytes free too, for a file of 907,294.
- Cause: neither tool tells: `qpdf a.pdf out.pdf` ends with 0 and Poppler's `document.save()` returns True, both with an empty file. `common.write_over` (common.py:92-99) renames whatever
  is there; `PdfWriter._fill` (kite-preview:551-562) and `_qpdf` (preview.py:1091) believe them. By marks and pages it was so before this branch; by values it is new.
- Mend: before the rename, look at what was written: not empty, `%%EOF` in its last 1,024 bytes, and Poppler opens it with the expected number of pages; the same after `doc.save()` in `_fill`.
  Else ENOSPC when `statvfs` says so. Then "No space left" is said, as it is when Python writes.
- Beside it: a full disk is sometimes called "Something in this PDF is damaged ..." (kite-preview:633), which sends the person the wrong way.

**2. A PDF that is renamed, moved or deleted while it is open cannot be saved, exported or printed: all that was typed is lost.**
- Reproduce: open, fill in, rename the file in Files, Ctrl+S: "Could not save: No such file or directory". Export and Print say the same. The same when a PDF whose pages were
  inserted goes before the first Save.
- Cause: the file is held only at the first Save (`Held(s["path"])`, kite-preview:4178-4182), not when it is opened, as docs/lessons/pdf-forms.md and the class's own words say.
- Mend: hold it in `read_pdf` (kite-preview:388) from the first moment, and read from what is held. This mends 3 and most of 4 as well.

**3. Exporting over the opened file and then saving applies everything twice.**
- Reproduce: three pages, move the third to the front, Export, choose the file's own name, Replace: 3, 1, 2. The window stays "Edited". Ctrl+S: the file has **2, 3, 1**, without a word.
  With a signature: it is in the file twice. With a deleted page: "Something in this PDF is damaged".
- Cause: as in 2: `export` (kite-preview:4308) replaces the file from which the next Save starts. "Save a copy..." of a signed PDF goes the same way.
- Mend: 2's; and an export onto `self.path` should be a Save (mark it as saved).

**4. What another program did to the file meanwhile is overwritten, or mixed with ours, without a question.**
- After our first Save: another program fills in "email", we change "code" and save: "email" is the old one again. Two Preview windows with the same file do it to each other. Before this
  branch the second Save started from the file as it was then: this is new.
- Before our first Save: another program changed the order of the pages; words put on page 3 are saved on page 2.
- Cause: Save never compares the file with the one it opened or wrote (kite-preview:4170-4189).
- Mend: keep (device, inode, size, mtime) at opening and after each Save; when it differs at Save, ask: a copy, over it, or not.

## Security, and saying what is not true

**5. "Signed by Your Bank and Notary, and not changed since." about a page the bank never signed.**
- Reproduce: a PDF signed by "Your Bank"; append another content for the page ("YOU OWE ME 1,000,000 EUR"); sign the result with any self-made certificate. `check_signatures` says
  `[('Your Bank', 'same'), ('Notary', 'same')]`. Anybody can make such a file.
- Cause: pdfform.py:386-388 takes everything between two signatures for the second signature; it may be anything.
- Mend: drop those three lines. "same" only for a signature that covers the file to its end; for an earlier one: "Something was added after Your Bank signed."
- A test holds the wrong sentence in place: `words([("A", "same"), ("B", "same")])` in test_preview_forms.py is right only for two signatures of the whole file, which cannot be.

**6. "Something was added since; what was signed is still as it was" is said while the page shows something else.**
- Reproduce: 5 without the second signature. The sentence is true of the bytes and false of what the person sees.
- Cause: `signed_words`, pdfform.py:412-413.
- Mend: "Something was changed or added after it was signed. What you see may not be what was signed." (and that the name is not checked, which only "same" says now). Better still, but larger: offer the signed state, the first bytes up to the
  signature's end.

**7. A PDF with an invisible signature is treated as unsigned: no line, no question, and Save breaks the signature.**
- Reproduce: a contract without other fields whose signature's place is [0 0 0 0]: that is how most programs sign invoices and contracts. No notice; words put on it and saved: pdfsig says "changed". The same for a
  signature whose field is on no page, also beside an ordinary form.
- Cause: `read` leaves out fields without a size (pdfform.py:320) and then returns None when no group is left (337); `form.signed` is only looked for among the fields of pages; `has_form` (245) does not see the others.
- Mend: ask `doc.get_signature_fields()`, and keep the Form when `form.signed`. (`check_signatures` calls the ones that are on no page "unknown", as `widgets()` does not find them.)

**8. Opening a PDF can overwrite another file of the person's.**
- Reproduce: a PDF with a password in a folder whose name has a line break: `.../x<newline>/home/NAME/Documents/victim.pdf`, and a PDF `.../x` beside it (a ZIP can bring both). Type the password: victim.pdf holds
  qpdf's JSON now. With an ordinary odd name (`letter.pdf<newline>--json-key=encrypt`) comb and "has to be filled in" are not known, and Save fails.
- Cause: `_qpdf(..., asked=True)` gives qpdf its arguments one a line (preview.py:1091-1095). By Save it was so before; since `pdf_objects(path, password)` opening is enough.
- Needs the person's name and password from the attacker's letter: unlikely, but a write.
- Mend: refuse "\n" and "\r" in any of the arguments; or give the path as /proc/PID/fd/N (2's mend does it by itself) and only `--password-file=-` on standard input.

**9. What was cleared from a field is still in the file.**
- Reproduce: an IBAN in a field, Save, close; open, clear the field, Save, send: the IBAN is in the file as text.
- Cause: Poppler adds at the end (as described in PREVIEW.md); the old value stays in front of it.
- Mend: say it in PREVIEW.md at least; or write a file that bears no signature anew through qpdf (it drops what nothing points at).

**10. A small file takes the memory.** 48 KB (one field, 3,000 packed lists of zeros): qpdf 837 MB and Preview 368 MB for 7 s, and in proportion: 200 KB should be enough for 3 GB (that size was not tried). Cause: `subprocess.run` without a
limit (preview.py:1094), the whole answer in memory. Mend: `RLIMIT_AS` of about 1 GB for qpdf and at most some 100 MB of answer; beyond it the form is read by what Poppler says, which `read` can do already.

**11. A field with 2 MB of text, or a drop-down with 30,000 lines, stops the window** for more than 20 s, as soon as Tab or a click goes there; 3,000 empty boxes to sign in make opening take 14 s (`_covered`, pdfform.py:234, looks through
all annotations for each). 100 KB of text: 0.3 s; 3,000 lines: 0.9 s. Mend: a limit for what is shown in the control; the page's stamps gathered once.

**12. After a crash or power cut in the middle of a save** the PDF is as it was (killed three times: whole each time), but `.kite-preview-*.pdf` and `.kite-save-*.pdf`, copies of the filled-in form, stay hidden in the person's folder for good, and
once `kite-preview-*.json` with the values in /tmp. For a PDF with a password that JSON is written to /tmp without the password (0600), not in the runtime folder as the rest (`update_pdf`, preview.py:1113). Mend: `dir=` the runtime folder; clear old ones of ours in a folder at the next save there.

## Wrong result

**13. In a field shown at several places, or whose place is an object of its own, the field keeps its old value.**
- Reproduce: formpdf's `nested()`, or any `<< /T (both) /V (x) /Kids [...] >>`: type "new", save: both places have /V "new", the **field** still has /V "x" (without an old value: none). Text, drop-downs and lists; check boxes and
  radio buttons are right.
- What it does: by the PDF format the value is the field's. A program that reads the form's fields from the top (what an office does with a form it receives) gets the old value or nothing. qpdf and Poppler, which start at the place, show
  the new one. Acrobat and pypdf were not tried.
- Cause: Poppler sets only the widget; `changes` puts it right only for values Preview draws itself (pdfform.py:719-729).
- Mend: for each changed field with /Kids: /V (and /I) into `terminal(...)`, and out of the widgets.

**14. Words that do not fit are cut off, on paper and in the file, and nobody is told.** A name of 66 letters in a field of 240 points: "Ann Maria Example-Longname of the very lo". The control scrolls, so it looks well while typing. Mend: when the field is left and
its words are wider (or, in several lines, higher) than it: "Not all of it fits: only what you see is printed", or a mark at its edge.

**15. "Type that in yourself" about a sum that cannot be typed.** A total is usually read-only in the file: 10 + 20 = 30, the 10 changed to 100: the total stays 30, a click says it cannot be changed, and it is saved and sent so. Cause: the notice of
kite-preview:3564 does not look. Mend: let a field that is worked out be filled in although it is read-only; else say "The total may be wrong now: fill this form in with another program".

**16. A signature, words and marks are saved elsewhere than seen when the page's CropBox is larger than its MediaBox** (allowed; the smaller counts). CropBox [-50 -50 700 900] on A4: 50 points to the left and down.
Cause: `page_box_origin` (preview.py:1186) takes the CropBox's corner. Mend: the larger of both boxes' left and bottom.

**17. In a list that takes several, an arrow key throws away what was chosen.** Tab into it, Space, Down: only the next line is chosen. Ctrl+arrow keeps it, which nobody knows (the code says so itself for the mouse, formview.py:515). Mend: the arrows only move, Space chooses.

**18. Two options with the same export value:** the second is chosen and shown, the file says the first (no /I). Rare. Mend: write /I.

## Annoying

- **19. Opening waits for the form.** 1,000 pages with 30 links each and one field: 0.05 s before, 1.6 s now, before anything is seen, on an i5; many times that on the Chromebook (not measured there). Show the pages, then the fields.
- **20. Inserting a PDF stops the window** while its form is read: 4.7 s with that file (`read_pdf` on the main loop, kite-preview:3800). `run_async`, as for opening.
- **21. After "Save a copy..." of a signed PDF** the window is still "Edited", and closing says "If you don't save them, they are lost", with Save, which breaks the signature, as the first button. They are in the copy. Count an exported state as kept.
- **22.** A read-only folder says "Permission denied", without a way out ("Export it to another folder").

## Cosmetic

- **23.** 400 px wide, the two lines of a signed PDF take a third of the window: the button stays beside the words instead of going under them (`_build_notice`, kite-preview:2541).
- **24.** 1366 x 768 at 125 %: "This is a picture of your signature, not a digital signature" is cut through the middle at the lower edge of "New signature", and no scroll bar says that there is more. It belongs above the pad.
- **25.** `Held.__del__` writes a traceback to the log when the file is gone (`fd` was never set).
- **26.** The command at the top of test_preview_forms.py for a desk does not work: no `kiteapps`, no /packages there (`--bind packages:/packages` and PYTHONPATH are needed), and with a Preview open already it crashes.

## Tried, and it held

- The file after filling in: `qpdf --check` clean; turned (also -90 and 45), cropped, UserUnit, corners the wrong way round, the same picture as in the window. Comb, longest length, several lines, right-aligned, letters that grow with the field, € „q“ ÿ ½, Arabic, Japanese, emoji.
- Export values, lists with several chosen, a drop-down with words of one's own, a value that is no option, radio buttons with states 0, 1, Off2 over two pages, check boxes on two pages, the same name twice.
- A deleted page's field, value and text are not in the file any more; an inserted PDF with the same names keeps its values (`f0+1`), also when all pages of the first go.
- A PDF with a password saved four times (value, Japanese, page turned, value): password and values right. A maker's restrictions are the same after filling in and moving pages, and are kept to.
- Read-only file: said, still "Edited". Full disk where Python writes: said, the original whole. Killed in the middle of a save: the original whole. Closing during a save that fails asks again (read in the code, not tried).
- Signed and changed inside: "changed". A hole in what is signed: "unknown". A line break in a signer's name does not come through.
- Letters of 100,000 points, a field of 10,000 km, damaged forms: no hang, no crash.
- Signatures: folder 0700, file 0600.
- By keyboard alone through every field, signing, saving; a finger in a field; a long option and a long signer's name wrap; dark, 125 %. `desk check` finds no nameless control and no cut words in Preview.

## Not looked at
What the log keeps, a long description's tooltip, real hardware, a pen, Orca's voice, Acrobat, the Chromebook's speed, Camera.

## What became of it (27 December 2026)

A = 4a8af7dd, B = 23bd60e3, C = 77675c65, D = 931e4db6, E = e3f41bf4. Tests: tests/shell/test_preview_forms.py; "shown" = seen to fail without the mend.

- **1.** Mended in A: what was written is looked at before the rename (`pdffile.whole`: an end, the table where the end says, the number of pages), also each step in between; "There is no room left on this disk." Test on a full /dev/shm, for a value,
  letters of our own, pages and a signature (shown). **Pictures, Paint and Notes do not have the hole:** PNG, JPEG, TIFF, BMP, WebP and cairo's PDF and PNG all report the error on a full tmpfs. Notes' export did not wait for the disk before its rename: mended too.
- **2, 3.** Mended in A: held in `read_pdf`; renamed or moved: saved there; an export onto itself is a Save (shown).
- **4.** Mended in A: asked (a copy, over it, or not), after each Save too. A program that writes into the very file: a copy without a name is made at the first change (shown); above 100 MB there is none, and Save then refuses and says why.
- **5, 6, 7.** Mended in A: only a signature that covers the file to its end is "not changed since"; "Something was changed or added afterwards: what you see may not be what was signed"; signatures without a size or a page are found (5 and 7 shown).
  Showing the signed state (the first bytes): not built, it is a feature of its own.
- **8.** Mended in A: a password goes in by `--password-file=-`, paths as /proc/PID/fd/N or on the command line, line breaks in a password are refused (shown). No temporary names are left but the file beside the target.
- **9.** Mended in A for PDFs without a digital signature (written anew by qpdf, test). **Stays** for signed ones: writing them anew would break the signature altogether. Said in PREVIEW.md.
- **10.** Mended in A and B: 256 MB and 40 times the file's size, 2 GB at most, 48 MB of answer, a minute (shown). Found on the way: qpdf without memory leaves objects out and ends with "written"; that is a failure now. Reached by `prlimit` for qpdf;
  what is read here runs on a thread and is bounded by the answer's size, not by a scope of its own.
- **11.** Mended in A, C and E: a text above 60,000 letters is shown in a window, a piece at a time; lists are made as they are scrolled; stamps are gathered once a page (shown). **Stays:** Poppler itself needs more than 20 s to draw a page with
  a field of 2 MB of text without a look of its own; it does so on its thread, the window goes on, the page stays empty.
- **12.** Mended in A: working files have no name; the last one's name says whose it is, and it is removed when a PDF of that folder is opened or saved after a crash (shown).
- **13, 18.** Mended in A: /V and /I in the field, not in its places (13 shown).
- **14, 15, 16, 17.** Mended in A (shown).
- **19, 20.** Mended in A: pages first, then the form; inserting runs aside (test).
- **21.** Mended in A: an exported state counts as kept. **22.** Mended in A: "Nothing can be written to its folder. Save a copy in another one?" (seen).
- **23.** Mended in A and D (seen at 400 px). **24.** Mended in A and C (seen at 125 %). **25, 26.** Mended in A.

## Second look (27 December 2026, cc2e3912)

By the auditor of the first part, with the same reproductions run again and the mends attacked. No product code was changed. 102 tests of Preview and printing pass. "Before" is 8039e45d, on the same files.

| Finding | Now |
|---|---|
| 1 | Holds: 0 and 4,096 bytes free, for a value, own letters, a mark, a page less: "no room", the original whole, still "Edited" |
| 2 | Holds: deleted, renamed, moved to another folder, in the Trash, inserted file gone, a stick unmounted under it: saved, exported, printed |
| 3 | Holds: onto itself is a Save, once; pages 3, 1, 2 stay 3, 1, 2; one signature |
| 4 | Holds: asked each time, two windows too. Above 100 MB: see 30 |
| 5, 6 | The sentences are right, **the way to them is not: see 27** |
| 7 | Holds: on the page without a size, on no page, beside a form: said and asked |
| 8 | Holds: the other file is untouched, comb is known; passwords with a space in front, @, =, letters with accents |
| 9 | Holds without a digital signature; stays with one, and is described |
| 10 | Holds: the file of 48 KB ends at 249 MB of qpdf. **But the limit hits honest files: see 29** |
| 11 | Holds: 0.1 s with 2 MB of text and with 30,000 lines; 3,000 boxes to sign in 0.6 s |
| 12 | Holds: killed five times, the original whole; one hidden file, and `sweep` takes it but not one of a program that runs, nor a person's own |
| 13 | Holds in ordinary files. **Not with a widget that Poppler does not count (28), nor beyond the limit (31)** |
| 14, 15, 16, 17, 18 | Hold (seen; no false alarm in fields that are just full) |
| 19, 20 | Hold: 300 MB seen after 1.4 s; inserting holds the window 0.00 s |
| 21, 22, 23, 24, 25, 26 | Hold. (21: changed again after the copy, it asks) |

### New

**27. (security) "Signed by Your Bank, and not changed since." can still be had for a page the bank never signed.**
- Reproduce: the PDF of finding 5 (signed by the bank, page replaced). In the same addition put a widget **without /FT** in front of the bank's on the page and in /Fields, with /V = a signature of one's own over the whole file. Preview says exactly that sentence and
  nothing of the other signature. The same with `/FT /Zz`; with `/Kids []` or without /Rect it adds a line about "Whoever".
- Cause: `widgets()` (pdfform.py:137) counts places on its own and hopes that Poppler counts the same. Poppler leaves out what has no kind it knows. So `ends[ident]` (405) is another signature's end than the one whose name and state Poppler gives.
- Mend: take name, range and state from one source. `pdfsig` (poppler-utils) prints all of them for each signature; the hole then has to be looked at with *its* range. Counting alike, or comparing names, can be led astray again. At the least: "same" only when there is one /ByteRange
  in the whole file, also in dictionaries that are not objects of their own.

**28. (wrong result) The same counting puts values into the wrong field.**
- Reproduce: a form whose first widget has no /FT, an unknown one, or `/Kids []`. 日本 typed into "first" is saved as the value of the widget in front of it, and "first" is empty in the file. "Has to be filled in" and comb move by one field as well.
- Mend: match by more than the number: the page's `get_form_field_mapping()` against the widgets by place (/Rect) and full name; where they do not agree, treat the form as `simple`.

**29. (loses work, new) A small PDF with many objects cannot be saved or exported any more.**
- Reproduce: 2,100 pages with 60 links each and packed objects, 2.1 MB, **without any form**: highlight, move a page: "This PDF takes more memory or time than Preview gives it." Before: saved in 4 to 7 s. With a form the same for a typed value. With 1,400 pages (1.4 MB) it goes.
- Cause: `256 MB + 40 x size` (pdffile.py:201) is 337 MB here; qpdf did it within 600 MB (not within 400). A handbook of a program or a standard is such a file: the smaller it is packed, the less it gets.
- Mend: when the person saves, the limit is there for the computer, not against the file: half of the memory there is, 1 GB at least. The narrow limit only for reading a form at opening.

**30. (loses work, rare) Above 100 MB a new date is enough to lose everything.**
- Reproduce: 117 MB, words put on it, then only its time changed (`touch`; a program that syncs does that): Ctrl+S asks "changed by another program", "Save over it" is refused with "what you did no longer fits it", and so is Export.
- Mend: when size and content are the same (compare a checksum made at the first change, or first and last MB with the table), go on; and copy when there is room for it, however large.

**31. (wrong result) Beyond 48 MB of qpdf's answer a form is read "simply", and nobody is told.** The file of 29 with a form: a field that has to be filled in is not marked, no comb, the total is read-only again and nothing says that it is not worked out. By the code finding 13 is back there too
(`apart` is never set; not proved, as the save failed). Mend: a line "Preview knows only part of this form", and read only the form's objects (`--json-object`), as `page_objects` does for pages.

**32. (annoying) A closed window keeps its PDFs open until the last window goes.** 20 windows opened and closed beside one that stays: 60 files open, 184 after 60 (before: 20 and 62). The limit is 1,024. It means that a stick stays "busy" after its PDF was closed (before too), and that the
nameless copy of up to 100 MB stays on the disk (follows from it, not measured). Mend: `_closed()` (kite-preview:5046) empties `sources`, the history and the worker's documents.

**33. (annoying) Slower with large files.** 92 MB without a form: saving 3.7 to 10 s (before 1.4 to 5.5), as it is written twice and looked at. Printing it untouched holds the window for up to 0.84 s (before 0.01): `keep()` on the main loop, kite-preview:4425. Mend: that one on a thread.

**34. (was so before) A PDF that claims more pages than it has does not open:** "'NoneType' object has no attribute 'get_size'". /Count too large, or an entry of /Kids that is null or missing. Mend: leave out the pages Poppler does not give, or say it in words.

### Attacked, and it held
- Broken but readable PDFs open and save, marks, moved pages and values: no end, 3 KB of words or nulls after it, words before it, a wrong table, no `endobj`, wrong lengths, no /Type, no /Parent, /Count too small, a page twice, an odd version. Their links stay. The same for signed ones with a wrong
  table or without an end.
- 300 MB, 2,000 pages: opened in 1.4 s, its form after 2.8 s; value, own letters, mark, moved page saved in 19 to 31 s, the window held 0.12 s at most, 250 MB.
- Renamed and the name taken by another file: asked. A link stays a link. A second name (hard link) keeps the old file.
- 50 PDFs one after the other in one window: 21 files open.
- The questions: "Save a copy..." is what Enter does, Escape does nothing; no answer loses anything without saying so.
- Preview without a form, 3 to 1,400 pages: nothing lost against before (links, marks, pages), bookmarks stay now after moving pages; small files as quick as before.

Not looked at: gvfs, SMB and OneDrive's folder (whether their numbers for a file change by themselves, and Preview would then ask each time), real hardware, Acrobat.

### What became of 27 to 34

F = 8f48f483. Every mend was taken out once and its test failed.

- **27.** Mended in F. `check_signatures` takes name, range and state from the signature's own object and nothing from a field: its /ByteRange cuts the bytes out, the gap has to be its own /Contents, `openssl cms -verify` says whether they fit, and with which certificate.
  Forged in eleven ways (formpdf.FORGED: no kind, an odd kind, inherited, /Kids [], the same name, on no page, twice on a page, the bank's field led to another value, a value inside the field, the bank's value with a range over all, without a range), and a line break in the
  certificate's name: never "Your Bank, and not changed since". openssl is on every KiteOS (kite-system needs ca-certificates, which needs it; kite-update uses it already).
- **28.** Mended in F: `match()` by page, place, full name and kind together; where that leads to none or to several fields, nothing can be filled in there, and it is said. A value whose field is not found when saving ends the Save.
- **29.** Mended in F: opening counts the objects too; saving gets half of the memory, 1 GB at the least, then says "This is a very large PDF. It takes longer to save…" and goes on without a limit; without a form there is none from the start.
  2,100 pages with 60 links (2.2 MB): saved in 5 to 6 s without a form (before the branch 4 to 7), 16 s with one.
- **30.** Mended in F: size and contents (whole up to 8 MB; else the beginning, the end and sixteen places); a copy of any size where there is twice its room and 500 MB.
  A change in the middle of a file above 8 MB that keeps its size and misses all sixteen places is not seen.
- **31.** Mended in F: beyond the limit only the form's objects are read (required, comb, scripts are known again), and a form of which only part is known says so.
- **32.** Mended in F. **33.** Printing: mended in F (on its thread). Saving a large file **stays** slower than before: it is looked at before it replaces the old one, and written once more when a value was filled in.
- **34.** Mended in F: opened with the pages that are there, and said; with a password it says in words why not.

## Third look (27 December 2026, 7f75c9b7)

Only what changed since the second. No product code was changed.

- **27 holds.** All seven of my forgeries, a range from 1, a wider gap, one past the end, a negative one, junk instead of a signature: never "Your Bank, and not changed since". Two honest signatures, one with a password, CAdES, PSS, without a certificate inside, two people in one: right or
  "cannot tell". A value added later: "changed or added afterwards" for each. Invisible signatures are named now. No name reaches a command line, no temporary file has a name. A revoked or expired certificate is not noticed; "does not check whether the name is true" is said each time. See 35 to 37.
- **28 holds, and ordinary forms are not refused.** No field unsure in: all PDFs of formpdf, cropped, turned, UserUnit, flipped or missing boxes, one place on two pages or twice on one, odd names (empty, UTF-16LE, UTF-8, tab), parents without a name, half off the page, two groups of one name, fourteen damaged
  files, and the two real forms on this laptop (cups), filled in and read back. Refused now though they could be filled in before: two objects of the same name at the same place, and a /Rect with one number that is an object;
  both are rare, and it is said. Two of one name are one field for Preview anyway: they could be taken in their order.
- **29 holds.** 2,100 pages, 2.1 MB: without a form saved in 7 to 9 s, with one too, value and own letters in the field itself. 295 MB, 2,000 pages: seen after 0.8 s, saved in 28 s, the window held 0.05 s.
- **30 holds.** A new date alone, before and after the first change, 117 MB: saved, not asked. See 38.
- **31, 32, 33, 34 hold.** 51 windows opened and closed: 17 files open, as after the first; 25 changed ones closed: 16. Printing 92 MB untouched holds the window for 0.01 s. Wrong page counts open, are said, and save.

**35. (says what is not true) An honest signature of two older kinds is called "changed since: it is no longer what was signed".** `/adbe.pkcs7.sha1` (what is signed is the SHA-1 of the range, inside the signature) and a file with only an office's time stamp (`/ETSI.RFC3161`). Seen with files made for it, unchanged.
Cause: `_one_signature` compares the range with a signature that holds something else, and the second try with `-no_content_verify` makes that "changed". Mend: "changed" only for the detached kinds; for sha1 compare what is inside with the range's SHA-1, for a time stamp its own digest; else "unknown".

**36. (security, small) A name can speak as Preview.** A self-made certificate for "Your Bank, and not changed since. KiteOS has checked the name" gives: "Signed by Your Bank, and not changed since. KiteOS has checked the name, and not changed since. ..." A sign that turns the direction of writing (U+202E) comes
through too. Mend: the name in quotation marks (“…”), without control and direction signs, 60 letters at most.

**37. (hostile files, small)** Each signature starts openssl two or three times, without an end to their number: 300 in a file of 21 MB took more than a minute on the desk, went on by itself, and then the notice made the window 1,813 px high. Mend: the last ten at most, five names and "and 295 more", and stop when the window is closed.

**38. (very rare) A change by another program in the middle of a PDF above 8 MB, of the same size and outside the sixteen places, is overwritten without a question** (117 MB, in place and as a new file). A program that saves a PDF anew changes its size, or the table and /ID at its end, which are looked at: only a tool
that patches bytes gets by. No reason to wait. It costs nothing to close, though: what was opened is held, so when size is the same and the date is not, compare the two files whole at Save (117 MB: 0.3 s from this disk, 295 MB: 0.8 s); nothing has to be read at opening. For a file changed in place whose copy was
not made, the places stay.

### What became of 35 to 38

All four mended in the commit "Audit 24: 35 to 38"; each mend was taken out once and its test failed.

- **35.** "Changed" only for the two detached kinds, and only when the signature names a digest that can be compared; `adbe.pkcs7.sha1` is compared with the SHA-1 inside it; all other kinds "cannot tell". A time stamp alone: "This PDF has a time stamp, not a signature. Preview does not check it."
- **36.** Names in quotation marks, without control, direction and line signs and without quotation marks of their own, 60 letters at most; the line takes no markup.
- **37.** The last 20 signatures, none begun after 5 seconds or once the window is closed; five names and "15 more"; "280 more signatures were not checked."; eight lines at most, the whole in its tooltip.
- **38.** Another date and the same size at Save: compared whole, on a thread, also after a Save of ours. **Stays** for a file that was written into and of which no copy could be made (no room): there the sixteen places are what is known.
