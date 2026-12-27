# Preview (kite-preview)

KiteOS 2.x's viewer for pictures and PDFs: one app, shown as **Preview** in Start, and the
default for every picture type and for PDFs. It replaces the Images app (`kite-images`,
removed 2026-12-03); `kite-images` is still a command that starts Preview, so older pins,
scripts and habits keep working.

## Research: what a "preview" app is for

The owner asked for something like the viewer on a Mac (2026-12-03). That kind of app is
not just a picture viewer. It is the place where everyday files are *looked at and lightly
worked on*, without opening a heavy editor:

- **One window for pictures and PDFs.** A picture opens with the others in its folder;
  a PDF opens with a sidebar of page thumbnails.
- **Light editing, not an editor.** Pictures can be cropped, turned, straightened, flipped,
  resized, given a filter and have their colours adjusted (exposure, contrast, saturation,
  warmth, sharpness). Markup goes on top: pen, lines, arrows, boxes, ovals and text, and
  areas can be blurred or pixelated to hide faces, names and numbers.
- **PDF work.** Search the text, select and copy it, highlight, underline and strike out,
  add notes, and turn, delete, reorder or insert pages, including pages from another PDF.
- **An Inspector.** The file's size, dimensions, dates, page size and camera details.
- **Export to another format.** Save a copy as PNG, JPEG, WebP, TIFF, BMP or PDF.
- **Print.** Pictures and PDFs, as they are shown.
- **Slideshow and full screen.**
- **Sign and fill in forms** (since 27 December 2026, below). **Share** is on the Mac too; see "Later".

Preview is a KiteOS app. It uses the KiteOS toolkit (`kiteui`), its colours, icons and
words. No other company's names, artwork or wording are copied.

## What v1 does

| Area | In v1 |
|---|---|
| Opening | Pictures (JPEG, PNG, GIF with animation, WebP, BMP, TIFF, SVG, ICO, AVIF if the loader is present, PPM) and PDFs, including password-protected PDFs (it asks for the password). The file's first bytes decide the type, then its extension. One running app; each file opens in its own window. A picture opens with the rest of its folder in the sidebar. |
| Sidebar (F9) | Folder pictures, or PDF page thumbnails drawn only while they are visible. |
| Zoom | Fit, actual size, width (PDF), whole page (PDF), Ctrl + / −, and a menu on the zoom label. Pages are drawn again at the new size. In a PDF with portrait and landscape pages, Width and Page fit each page on its own, so every page fills the view; a zoom you choose is one size for every page. |
| Picture edits | Crop to a selection (with handles and a size label), turn, straighten (any angle up to 45° either way, cut to the largest upright rectangle), flip, resize (by pixels, percentage or a preset, aspect kept), Adjust colour (exposure, contrast, saturation, warmth, sharpen), Filters (Original, Mono, Noir, Sepia, Vivid, Fade, Cool, Warm). |
| Picture markup | Select, pen, line, arrow, box, oval, text, blur, pixelate; three widths, six colours. |
| PDF markup | Select text and copy it, highlight (four colours), underline and strike out (in the markup colours), notes of several lines, words anywhere on the page (four sizes, the markup colours). |
| PDF forms | Fill in every kind of field, by mouse, finger or keyboard alone; saved as the form's own values. |
| Signing | Draw, type or photograph a signature, put it on a page or into a form's box, move it and make it larger. Kept for the next time in this account only. |
| Digital signatures | Says who signed a PDF and whether it was changed since, and asks before a change breaks that. It makes none itself. |
| PDF pages | Turn, delete, move up or down, drag to reorder, insert pages from another PDF. |
| Search (Ctrl+F) | Every match on every page, "n of N", next and previous, all matches tinted and the current one stronger. |
| Inspector (Ctrl+I) | Size, dimensions, dates, PDF title, author, page count and page size, and camera details read from the picture's EXIF. |
| Export (Ctrl+E) | PNG, JPEG (quality), WebP, TIFF, BMP and PDF (one page per picture). |
| Print (Ctrl+P) | PDFs: all pages, the current one or a range, as vectors, with turned and moved pages and new markup, saved or not, each page turned to suit the paper. A page that is no larger than the paper keeps its real size; a larger one is made to fit ("As large as the paper" and "Real size" are in the dialog). A PDF that asked for a password prints once it is open. Pictures: fitted to the page and turned to suit, with the edits that are shown. The dialog's Preview button opens the printed pages in another Preview window. |
| Slideshow (F5) | The folder's pictures or the PDF's pages on black, with a set time per slide. |
| Full screen (F11) | GTK 3 does not lay out a full-screen window's title bar, so a slim bar stands in for it: it slides in when the pointer reaches the top (over the markup bar too) with the name, the page and **Leave full screen**, and goes once the pointer moves down. |
| An empty window | Shows only "Nothing open": no sidebar and no Inspector. Opening a file while it is up uses that window. |
| Undo | Every change can be undone and redone (Ctrl+Z, Ctrl+Shift+Z / Ctrl+Y). |
| A picture it cannot read | Says so on the page ("Can't open this picture" and a few words why, never the path); the edit buttons go grey, and the arrows and the sidebar still go to the other pictures. Its thumbnail is a fixed broken-picture tile, never decoded again. |
| Narrow windows | Below about 820 px the Inspector folds away, and below 640 px the sidebar too (the settings stay as they were); the rotate and zoom buttons leave the title bar, Rotate right and the two Flips leave the markup bar (they are in the picture's right-click menu), and the facts under the title drop the picture size first. |
### Picture edits added on 2026-12-09

Where they are: with the markup bar open (Ctrl+Shift+A), **Blur** and **Pixelate** are the last
two tools in the middle group; **Straighten**, **Adjust colour** and **Filters** are buttons on
the right, after Crop.

- **Blur and pixelate (B, P).** Drag a rectangle over what should not be seen. They are marks
  like the others: Undo takes one away, they move with the picture when it is turned or
  cropped afterwards, and they are painted into the file when it is saved.
  - How strong: the area is averaged down to a grid of cells and only the grid is painted
    back (pixelate: square cells; blur: the same grid smoothed). A cell is at least 14 pixels
    of the picture, a sixth of the area's short side, and 1/150 of the picture's long side,
    so a line of text becomes one or two rows of cells and a face about six across. What is
    smaller than a cell cannot be read back at any zoom: two different patterns with the same
    average in each cell come out the same (`test_blur_and_pixelate_leave_nothing_to_read`).
  - A mark also hides the marks drawn under it before.
  - While it is dragged the area shows as a dashed frame; it is worked out once, on
    release, and kept until the picture under it changes, so panning and zooming cost nothing.
- **Straighten.** A slider from −45° to +45° (0.1° steps; the arrow keys move it). While it is
  open the picture turns live, a grid of six by six is drawn over what will be kept, and the
  corners that turn out of the frame are darkened. **Done** (or closing it) keeps the turn as
  one step that Undo takes back; the picture is cut to the largest upright rectangle that has
  no empty corner (`pv.straighten_rect`), less a pixel at each side.
- **Adjust colour** has two more sliders: **Warmth** (cooler, bluer to the left; warmer,
  golden to the right; black stays black) and **Sharpen** (0 to strong). **Reset** puts the
  sliders back and leaves the filter.
- **Filters.** A strip of small previews of the picture in each look: Original, Mono (black
  and white), Noir (black and white with deep shadows), Sepia, Vivid, Fade, Cool and Warm.
  One click shows it on the picture; closing the strip keeps it as one Undo step. A filter is
  part of the colour state with the sliders: the slider's saturation is multiplied by the
  filter's, and the sliders work on top of the look. **Original** takes the filter away and
  leaves the sliders as they are.

How it is done, without numpy (it would leave installed computers without a face sign-in
camera) and without a loop over the pixels in Python:

- The colour state is one tuple: exposure, contrast, saturation, warmth, sharpen and the
  filter's name (`pv.normal_adjust` reads the older three-number tuples too).
- It is applied in passes that each run in C over the whole picture (`pv.colour_plan`):
  1. exposure and contrast as a 256-byte table per channel (`bytes.translate` on each
     channel's slice, `raw[0::3]`);
  2. the saturation through GdkPixbuf's `saturate_and_pixelate`;
  3. the filter's tone curves and the warmth as another table per channel.
  With no saturation change, the two table passes become one.
- **Sharpen** is an unsharp mask, out = picture + amount × (picture − blurred picture),
  clamped. The blur is cairo shrinking the picture to a half or a third and growing it back.
  The difference is split into its positive and negative parts with saturating sums
  (a − b = invert(invert(a) + b); cairo's ADD saturates, and invert is a byte table on the
  surface's own memory). Five byte passes and six pixman paints in all (`pv.sharpen_rgb`).
- Blur and pixelate shrink in cairo steps of at most 8 (cairo's box filter looks at no more
  than 16 pixels at a time), and are painted back with nearest-pixel or bilinear scaling.
- Straighten is one cairo paint of the turned picture into the smaller one.
- While a slider moves or a filter is clicked, the preview works on a copy of about the
  screen's size, once per change (an idle callback, not a timer). The whole picture is done
  once, when the popover closes, as Adjust colour always did.
- The filter strip's previews are drawn when the strip opens, from that small copy, and only
  again when the picture, its edits or the sliders have changed.

Measured on the development laptop (Core i5-1145G7), 4000 × 3000 JPEG, 2026-12-09:

| Work | Time |
|---|---|
| Exposure, contrast and saturation (as before) | 140 ms |
| … with warmth too | 250 ms |
| A filter (Sepia; Vivid with exposure) | 185–200 ms |
| Sharpen alone | 525 ms |
| Everything: all sliders, Fade, sharpen | 700 ms |
| Straighten 7.5° | 170 ms |
| Blur 1200 × 900 and pixelate 600 × 80 | 6 ms |
| The whole picture as Save makes it, in Preview: two marks, a 4° straighten, Vivid, warmth, sharpen (3816 × 2738) | 900 ms, then 26 ms to write the JPEG |
| A slider moved, on the 1280 × 720 copy (warmth / sharpen) | 13 ms / 41 ms |
| A filter clicked, on the copy | 12 ms |

The Chromebook's Celeron N4020 is slower; on its 1366 × 768 screen the copy is about a
million pixels, so a sharpen preview should still take well under a quarter of a second, but
only the device can tell.

### Forms and signatures (27 December 2026)

**Filling in.** The fields are tinted; one that has to be filled in has a red line while it is empty. A click, a tap or Tab
goes into a field, Tab and Shift+Tab through all of them in the document's order (by rows or columns where the page says
so), Enter to the next one, Esc out of it. Arrows choose in a group of radio buttons and in a drop-down, a letter jumps to
the option that begins with it. Undo goes back a word at a time, also after saving. A date's pattern is shown in the field.

- **How it works** (`kiteapps/formview.py`): the page draws tints, and only the field that is being filled in is a control
  of GTK's own, laid over its place. So 300 fields scroll as fast as none (3.4 ms a frame), and the on-screen keyboard and a
  screen reader find an ordinary entry, check box or list, with the words the form has for it. The page is not drawn
  again with each letter, and the control stays to be seen until the page has been drawn with what was typed.
- **Reading** (`kiteapps/pdfform.py`): Poppler knows the fields. What it does not tell (comb, required, alignment, scripts, tab
  order, hidden ones, a page turned in the file) comes from qpdf's JSON, once, and only when there is a form. A PDF without
  one costs 2 ms for 1,000 pages.
- **Saving:** Poppler puts the values in, then qpdf writes the file anew: Poppler only adds at the end, so that a value that
  was cleared would still be in the file for whoever looks for it. Not so in a PDF that bears a digital signature: there
  what was in it stays as it is, and with it a value that was cleared. Marks go in through qpdf as before.
- **A field's value is written into the field** also where it is shown at several places (Poppler writes it into the places
  only, and a program that reads the form from the top gets the old one).
- **What does not fit** is said when the field is left: it scrolls while it is typed, and is cut off on paper.
- **Which field is which:** Poppler and qpdf read the same file and do not agree about all of it. A field is matched by its page,
  place, full name and kind together, never by its number; where that does not lead to one, nothing can be filled in there.
- **Large files:** to look at a form, qpdf gets memory in proportion to the file and the objects in it (2 GB at most) and a
  minute; is that not enough, only what belongs to the form is read, and then what Poppler knows of it, with a line that says
  "Preview knows only part of this form". To save, it gets half of the computer's memory, and once more without a limit;
  a PDF without a form has none. The pages are shown before the form is read. A text of more than 60,000 letters is shown in a window of its own.
- **Letters outside the usual Latin ones** Preview draws itself, on the screen, on paper and in the file (the field's
  appearance): Poppler writes Arabic letter by letter from the left, leaves out an emoji and embeds a whole font of 3 MB for
  one Japanese word. cairo makes a page of each with the letters it needs, and its objects are put into the PDF. The value
  itself is always the text. A program that draws the fields anew itself uses its own fonts.
- **Not done, and said:** scripts are never run: a form that works out a sum gets a line about it, and the sum can be typed in
  although the file says that it is read-only (as only a script was meant to write there). A form of Adobe's own kind
  only (XFA, "Please wait...") cannot be shown; beside an ordinary form, that second copy is taken out when values are saved,
  as it would show the old ones. Buttons such as Send do nothing.
- Whoever made the PDF may forbid filling in or adding: a line says so. Encryption and passwords stay as they were.
- What is typed into a password field is in the file as ordinary text, as in other programs; its tooltip says so.

**A form that is only a picture** (a scan): the **Write on the page** tool (T): click, type, click the next place. A tap or
click on such words changes them, dragging moves them, a corner makes them larger. Their colour and size are in the bar.

**Signing** (`kiteapps/signing.py`, `signatures.py`): **Sign** in the markup bar and in the More menu, or a click on a form's
"Sign here". Drawn (a pen's pressure makes the line thicker), typed in the handwriting font that is on the ISO already (Z003,
with ghostscript; without it there is no "Type"), or from a picture or a photo, from which only the ink is taken. Drawn and
typed ones stay lines in the PDF. Arrows move the chosen one, Shift and arrows change its size, Delete takes it away.

- Kept in `~/.local/share/kite/signatures`, a file each, 0600 in a folder of 0700. Nothing is sent anywhere.
- It is a **picture** of a signature, a stamp in the PDF, and the window says so. Preview does not make digital signatures.

**A PDF that bears a digital signature,** also one that nobody sees: a line says who signed it and what is proved, nothing
else. "Not changed since" is said only of a signature that fits and covers the file to its end. Of one that something came after:
"Something was changed or added afterwards: what you see may not be what was signed", also when a second signature covers
that. Name, range and state are taken from the signature's own object: what it covers is cut out of the file by its own range,
what it leaves out has to be its own value, and `openssl cms` (on every KiteOS) says whether they fit. When in doubt: "Preview cannot tell whether it was changed afterwards." Checked on this computer only, without the internet;
whether the certificate is to be believed is not checked, and that is said. The first change warns, and Save asks: a copy, here
anyway, or not.

### Saving: nothing is overwritten silently

- Changes stay in the window until **Save** (Ctrl+S). The subtitle says "Edited" until then.
- Closing the window, or moving to another picture, with unsaved changes asks:
  *Save the changes to "x"?*, with **Don't save** at the left, apart from **Cancel** and
  **Save**. Home and End ask too, as every move to another picture does.
- **Export** always asks for a name. If the file exists, the file chooser asks before
  replacing it.
- Every write goes to a temporary file next to the original, then is renamed over it, so a
  failed write never leaves half a file.
- Saving a picture in a format that cannot be written (for example SVG or GIF) opens Export
  instead.
- A JPEG that is saved again keeps its Exif (date, camera, place), its colour profile and its resolution
  (`kiteapps/keepinfo.py`); the small picture inside goes, and the camera maker's own block when something was cut off
  or painted over. Other kinds keep profile and resolution only.
- Saving, exporting and copying run on a thread (`write_file`, `common.copy_picture`): work goes on, a second save is
  not doubled, closing waits for the file.
- **A PDF is held from the moment it is opened** (`kiteapps/pdffile.py`, `Held`): Save, Export and Print start from what was
  opened, whatever happens to its name, so that changes can be undone and signatures moved after saving. A copy of it without
  a name is made at the first change (where there is plenty of room, when it is large), for a program that writes into the
  very file. A new date alone is no change: size and contents are compared. A window that closes lets go of all of it.
  Renamed or moved: it is saved there. Deleted, or changed by another program: Save asks (a copy, over it, or not).
- **What was written is looked at before it takes the old file's place:** neither qpdf nor Poppler says that a disk was full. It
  has to have an end, a table where the end says, and the right number of pages. Else the old file stays and the reason is
  said. (Pictures, Paint and Notes were tried on a full disk too: they get the error from what writes them.)
- A PDF that promises more pages than it has is opened with those that are there, and says so; what is held is a copy with its
  list of pages put right.
- Working files have no name, or are in memory for a PDF with a password. What a crash leaves of the last step
  (`.kite-save-NUMBER-MOMENT-*`, the program's number and the moment it began) is removed when a PDF in that folder is
  opened or saved.
- Moving a picture to the Trash (Delete) can be undone from the Trash.

### How PDFs are written

- **Annotations** (highlights, underlines, strike-outs and notes) are written as real PDF
  annotations, so other PDF readers show them and they can be edited there too.
  - They go in through **qpdf's JSON update**. Preview reads the file's page objects with
    `qpdf --json=2` and adds new annotation objects, turned with a page that is turned in the file. It then extends each page's `/Annots`
    list and writes the file with `--update-from-json`.
  - The rest of the file is copied as it was.
  - Poppler's GLib binding cannot be used for text markup: from Python its
    highlight, underline and strike-out constructors abort the process with a double free
    (checked in the VM on 2026-12-03). Poppler is used only for notes, and only when qpdf is
    missing.
- **Page changes** (moving, turning, deleting and inserting pages) also go through `qpdf
  --pages`, which copies the pages themselves. Text stays text, and links, fonts and form
  fields survive; bookmarks, attachments, tags and the title are the opened file's. A page
  that was deleted is not in the file any more.
- **Without qpdf**, or with a password-protected PDF:
  - if the only change is notes, Poppler writes them;
  - for anything else, the pages are drawn again into a new PDF through cairo. The text
    survives, but links do not. A PDF with a form is not saved that way: Preview says why instead.

qpdf is in kite-shell's Depends (153 KB to download, 341 KB installed; `libqpdf30` is
already on the ISO for cups-filters).

## Later (not in v1)

- A share menu: send to a phone over Bluetooth, attach to an email.
- Making and changing a form's fields; digital signatures with a certificate; running a form's scripts.
- Changing marks, words and signatures of an earlier session (they are in the page then, as other programs' are).
- Merging PDFs by dropping one sidebar onto another window (inserting pages from a file
  works now).
- Passwords on export, and PDF compression or "reduce file size".
- Shape recognition for drawings, a loupe and a measuring tool.
- Batch work on many pictures at once (resize or convert a folder).

## Battery

- Nothing runs while Preview is open and idle. There is no polling and no timer, apart
  from these:
  - the frame timer of an animated GIF, only while one is shown;
  - the slideshow's own timer, only while a slideshow runs, and a one-off timer that hides
    the pointer 1.5 s after it last moved there;
  - a one-off timer that hides a short notice.
- The pointer is followed in full screen only as GTK reports its moves; nothing runs while it
  is still.
- A thumbnail that cannot be drawn is remembered and never decoded again (it was decoded on
  every scroll before the 2026-12-03 audit).
- The picture edits run only when asked: a slider or filter preview once per change while
  its popover is open, the filter strip's previews once when it opens, a blur or pixelate
  area once when it is drawn. Nothing about them runs while Preview is idle.
- PDF pages and thumbnails are drawn **only when they are visible**:
  - each window has one worker thread with its own copy of the PDF;
  - each request replaces the last one, so scrolling quickly does not queue work for pages
    already gone;
  - up to 16 drawn pages and 400 thumbnails are kept, and the rest are dropped.
- Folder thumbnails come from the shared thumbnail list (`kiteapps.imglist`), drawn lazily.
- Preview runs as its own process, not inside `kite-apphost`. A bad PDF that crashes Poppler
  then takes only Preview down.
  - Cost: one more Python process while Preview is open (its memory was not measured).
  - The process ends when its last window closes.
- What it costs on battery while viewing has not been measured on the Chromebook. Only the
  device can tell.

## Keys

| Key | Does |
|---|---|
| Ctrl+O | Open |
| Ctrl+S | Save |
| Ctrl+Shift+S, Ctrl+E | Export |
| Ctrl+P | Print |
| Ctrl+Z / Ctrl+Shift+Z, Ctrl+Y | Undo / redo |
| Ctrl+C | Copy the selection (picture part or PDF text) |
| Ctrl+L / Ctrl+R | Turn left / right |
| Ctrl+K | Crop to the selection |
| Ctrl+I | Inspector |
| Ctrl+F | Search a PDF |
| Ctrl+Shift+A | Markup toolbar |
| Ctrl+0 / Ctrl+9 | Actual size / fit |
| Ctrl + / Ctrl − | Zoom in / out |
| Ctrl+W | Close the window |
| F5 | Slideshow |
| F9 | Sidebar |
| F11 | Full screen |
| Esc | Leave full screen or the slideshow, or close the search bar |
| Left / Right, Page Up / Down | Previous / next picture or page |
| Home / End | First / last |
| Delete | Picture: move it to the Trash. PDF sidebar: delete the chosen pages |
| S, D, L, A, R, O, T, B, P (markup bar shown, picture) | Select, pen, line, arrow, rectangle, oval, text, blur, pixelate |
| S, H, U, K, N, T (markup bar shown, PDF) | Select text, highlight, underline, strike out, note, write on the page |
| Tab / Shift+Tab, Enter, Esc | In a form: the next field / the one before, the next one, out of it |
| Arrows, Shift+arrows, Delete | A chosen signature or words: move, larger and smaller, take away |
| Tab, then Left / Right | Reach the tool group and move along it; Space chooses |
| Ctrl+Enter | Keep a note (Enter starts a new line in it) |

## Files

- `packages/kite-shell/usr/lib/kite/apps/kite-preview`: the app (GTK 3, Poppler, cairo).
- `packages/kite-shell/usr/lib/kite/apps/kiteapps/preview.py`: everything without a screen.
  - What a file is, settings (`~/.config/kite/preview.json`), export choices, crop,
    resize and straighten maths, colour tables and filters, the edit history.
  - The picture passes that need only pycairo: sharpening, and the grids of blur and
    pixelate.
  - PDF page lists, the qpdf commands and annotation objects, coordinates, search order, and
    a small EXIF reader.
- `.../kiteapps/pdffile.py` (a PDF on the disk: held, qpdf within limits, whether it is whole; no GTK), `pdfform.py` (a form's fields, values, drawing and saving; no GTK), `formview.py` (the fields and marks on the
  page), `signatures.py` (what a signature is, and where it is kept), `signing.py` (its windows).
- `packages/kite-shell/usr/share/kite/apps/preview.css`: its styling. All colours are
  theme names, so dark mode needs nothing extra.
- `packages/kite-shell/usr/share/applications/kite-preview.desktop`: the Start entry and
  MIME types. `etc/xdg/mimeapps.list` makes it the default.
- Icons, in the KiteOS theme (`artwork/icons/kite-icons.py`):
  - `kite-preview`: a page behind a coral picture. `kite-images`, `image-viewer` and
    `org.xfce.ristretto` are now aliases of it.
  - The `kite-preview-*-symbolic` tool icons (Fluent System Icons since 2026-12-23, `artwork/icons/symbols.py`).
- `tests/shell/test_apps_preview.py`, `test_preview_forms.py` (its PDFs are written by `formpdf.py`), `test_save_aside.py`: tests.
