# Forms and signatures in Preview (27 December 2026, branch claude/pdf-forms)

What a person can do, how it works and what is left out: docs/PREVIEW.md, "Forms and signatures". Here: what was learnt, and what is still open.

## Done
Filling in (all kinds of fields), words on a flat PDF, signing (drawn, typed, photographed), what a digitally signed PDF needs to be told; tests/shell/test_preview_forms.py (28), each important one seen to fail without its code. Looked at on a desk: light, dark,
125 %, high contrast, 400 px wide, a finger, the on-screen keyboard, pages turned in the file and by the person, 300 fields; the saved file in Brave and pdftoppm too.

## Faults of before, found on the way and mended
- A highlight or note on a page that is **turned in the file** (/Rotate) was saved a quarter of a turn away from its words.
- Moving, turning or deleting pages **lost bookmarks, attachments, tags and the title**: the pages went into an empty file.
- After Save a PDF was opened again: no Undo any more, and what was done meanwhile was refused. The window holds the file it opened (`Held`: /proc/PID/fd/N, which qpdf can open too); Save starts from it each time, so the file does not grow either.
- Pages of an inserted PDF are held as well: it may be deleted.

## What the audit taught (audit-24-pdf.md)
- **qpdf and Poppler end well with an empty file on a full disk.** Never rename what one of them wrote without looking at it. A shorter file shows in `startxref`: it points beside the table.
- **qpdf that runs out of memory leaves objects out, calls it a warning and ends with 3**, "written". `bad_alloc` in what it says is a failure.
- `qpdf @-` takes an argument a line: a file's name with a line break becomes two. `--password-file=-` takes the password alone; everything of the person's goes in as /proc/PID/fd/N.
- **Never match two readers' lists by counting.** Poppler leaves out a widget without a kind, qpdf lists it: one field further on, a value went into the wrong field and a signature's range was another's. Poppler does not tell a signature's range, so it is not asked about signatures at all:
  the signature's own object gives range and value, openssl the rest.
- A memory limit that looks at a file's size hits the honest file that is packed well. What the person asked for has no limit in the end.
- `prlimit --as=unlimited`, `--json-object=N,G` many times on one command, and qpdf refuses `--pages` when /Count is wrong ("after flattening pages tree"): the list has to be mended by JSON first.
- What came after a digital signature may be anything, also when the next signature covers it.
- A test on a full disk without root: Docker's /dev/shm (64 MB) filled up; by hand `unshare -rm` and a small tmpfs.

## What Poppler's GLib binding does
- A field's place is that of the page **before** its own turn, less the crop box; everything else is of the turned page. A field's number: page (from 1) << 16 | its place among the page's widgets that hang in the form's tree; the same order gives the object in qpdf's JSON.
- `text_set_text` writes /V into every widget too: whoever changes the field's /V by hand has to take those out. It leaves /RV (rich text) as it was, which Acrobat shows instead: taken out.
- A letter its fonts lack: a whole system font is embedded; Arabic comes out unshaped, emoji not at all.
- `document.save()` adds to the end, also in an encrypted file; an older digital signature stays true for its part.
- `signature_validate_sync(0)` asks nobody on the internet. It does not say whether the signature covers the whole file, nor what else hides in the gap: both looked at by hand (/ByteRange).

## GTK
- A finger's touch goes to the scrolled window first: a drag never reaches the page. A capture gesture above it turns kinetic scrolling off when the finger comes down on the chosen mark.
- A viewport scrolls to its focus child: with a page column as the child it jumps to the top. Dummy focus adjustments, and scrolling by hand.
- `Gtk.Overlay` with `get-child-position` puts a control anywhere; its box-shadow lies outside its place and has to be cleared by a redraw.
- The desk mounts files one by one: `sed -i` makes a new file that the desk does not see. Write in place, or start the desk again.

## Open
- Only real hardware: a pen's pressure, Orca's voice, Camera (the photo taken there is watched for by inotify), the speed of the Chromebook. Acrobat Reader was not tried (it is not free to try here); Brave's reader (PDFium) and Poppler show everything.
- Highlights and notes are still possible in a PDF whose maker forbids adding (as before); words, signatures and fields are not.
- For the merger: version of kite-shell; no new dependency (Z003 comes with ghostscript, which cups-filters needs), no polkit, no systemd. `read_pdf` gives a dictionary now, the PDF's history has a third part (values).
