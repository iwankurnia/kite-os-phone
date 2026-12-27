# List D of 2026.12.22: the apps and what older audits left (27 December 2026, branch claude/all-apps)

One line a point: done / was there / stays and why; how proved; what only real hardware can show. Desk = `tests/desk/desk`.

1. **Two spaces in some printers' names: done.** CUPS makes each sign it does not take an underscore, "ET-2850 Series (USB)" has two in a row and one at the end: `printers.shown()`. Test: test_printers_network.
2. **The print preview had its original's title: done.** The file, and so the window, is called "NAME (print preview)". Test: test_print.
3. **A subtitle under the control bar while paused: done.** A margin set while GTK shares out the room is forgotten by GTK for good (`_sized`): it is set right after it. Also: a jump while the film is paused showed no subtitle at all (it comes as the sink's
   "preroll"). Seen in the desk with a film and an .srt.
4. **Saving, exporting and copying a photo of 12 MP: done, on a thread** in Preview (PDFs too), Paint and Screenshot; Camera did so already. The window's longest hold-up is 11 ms (Preview, save), 60 ms (copy), 46 ms (Paint, save). Ctrl+S twice writes once, what is changed meanwhile is still
   to be saved, the next picture, another file and closing wait for the file; a PDF takes no change while it is written (it is opened again after it). A large copy goes to the clipboard by `wl-copy` as a PNG made on the thread (GTK made it on the main loop, for the clipboard's history at once).
   Test: test_save_aside (needs a compositor: `python3 /tests/shell/test_save_aside.py all` in a desk).
   - **Found: each redraw of an edited photo took 0.2 to 0.35 s** (a word shown over it, each step of a pen): cairo converted and shrank all 12 MP each time. What is in view is kept in its size on the screen now: 1 ms, and 0.05 to 0.1 s after a change of zoom. Compared with the old drawing at five zooms.
5. **Undo after Continue takes back the whole copy, and redo: done.** What a copy has made is listed beside its note (`copy-*.did`, on the disk once a second at most); Undo takes only what is still as large and as old as it was copied. Redo (Ctrl+Y, Ctrl+Shift+Z) for every step that can be undone: a copy comes
   back out of the Trash, a name goes only to the very thing it was taken from, nothing is written over, and a file that was changed since is not thrown away again. Test: killed at every step, gone on with, undone, redone, undone (copy and move), test_files_journal, test_files_undo.
   - Found: "Copied ... · Ctrl+Z to undo" at the foot of the window was gone before anybody could read it: it stays 5 s, or until a click or a key.
   - Lost by a power cut: what was copied in the last second or so may stay behind when it is undone. FAT: compared by size and time.
6. **Big folders: done, a view of our own** (`kitefiles/grid.py`, a Gtk.IconView without a model: its style sheet, windows and scrolling stay GTK's). 5,000 files, longest hold-up: one more file 416 -> 13 ms, a thumbnail that comes 579 -> 8, a step of the window's edge 345 -> 17, a full redraw 23 -> 2. Icons, Large, List
   and Tiles, with and without tick boxes, are the same as before to the pixel (2 of 255 at most). Tried in the desk: click, Shift, Ctrl, double click, rubber band with scrolling at the edges, all keys, typing a name, right click, dragging into a folder and at the edges, tooltips, a finger's tap, flick and tap to open,
   selection mode, dark, 125 %. A screen reader (asked over the real AT-SPI bus): names, places, chosen, focus; Atk's one function that Python cannot give (`ref_child`) is put into the class by hand, only when its place is certain.
   - New: a click on one of several chosen files chooses it alone when the button is let go (as Explorer); Down from the last full line goes to the last file.
   - **Preview's thumbnails** use it too (`Column`): a folder of 5,000 pictures opens in 1.7 s, not 4.3; a blue line shows where a dragged page will go.
   - Found: a PDF's thumbnails were twice too large and cut at 125 % and more, pictures' soft: mended. All thumbnails ever seen were kept: 240 now.
   - Only real hardware: a finger that drags a file, Orca's voice, the Chromebook's speed. In the desk a held finger starts no drag, with the old view neither.
7. **The wheel over a number box, drop-down or slider: was there in the rows of Settings only; done for every KiteOS app** (`kiteui.init`, as each control is made). One thing different from the list: with the keyboard's focus only a number box that was clicked or typed in changes; a slider or drop-down never does while the page can
   scroll (it has the focus after each use, and the next turn of the wheel changed it unseen). Quick settings are not touched. Test: test_wheel_on_controls.
8. **ICONIFIED: Camera was right already** (it hears it from the compositor, and notices when nothing is painted); **Screenshot done**, by the ticker that Clock uses: minimised, a recording's clock rests. Machines has frames for it too.
9. **Headphones pulled out: was there** (`kiteshell/unplug.py`: jack, USB, Bluetooth; every player through MPRIS; not for a choice in Quick settings). Added: Bluetooth that takes its sound away a moment before the device itself goes. Only real headphones can show the times.
10. **The older audits gone through** (docs/audit/1 to 6 and all "Left", AUDIT-desktop2.md, DESKTOP2.md, HANDOFF.md), about 70 points looked up in today's code, the rest taken as AUDIT-desktop2.md's table has them:
    no blocker of December's first audits is open, nor any "should" that was looked up (not proved again: A3-17, a window that once opened larger than the screen). Still so and mended:
    - **Preview and Paint threw away a photo's date, camera, place and colour profile when they saved it** (PREVIEW.md had it under "Later"): kept (`kiteapps/keepinfo.py`); the small picture inside goes, which would still show what was cut off or blurred. Test: test_apps_keepinfo, 3,000 damaged blocks.

## Compositor points, for that helper
- "Only this screen" to "only that screen" in one go shuts Task view. The pen put down while the mouse moves a window: the window hangs on the pointer until the next click (Wayfire's own move).
- The only screen goes while locked: kite-lock ends with a protocol error, black for 2.5 s. Two monitors of one make without a serial number share one side.
- A frozen shell misses events after about 130; `desktop.json` is behind until the next change of a desktop.

## Ideas and matters of taste: not built
Num Lock at the start; the double-click speed; a list of every file type; antialiasing and hinting; Hibernate in Quick settings' power menu; the computer's name; a program of one's own among the start-up apps; the taskbar on every screen; dragging screens into place, more than two of them; Undo for the desktop's icons;
"firewall" and "encryption" in Settings' search; picture subtitles (DVD, Blu-ray) in Video; signatures and forms in Preview; the printer applet (16 to 39 MB) only while something prints; whether titles stand left or in the middle; Battery saver with less motion.

## What it costs
Nothing new runs by itself. A copy writes its list once a second while it runs. Files' view keeps up to 24 MB of names it has drawn, Preview one picture in the size of the window.

## After the audits of 2026.12.22 (audit-22-use, audit-22-safety)
- **F1** the held file goes along with Ctrl+drag, in Icons and in Details. **F2** the pointer shows what will be done (`kitefiles/dragging.py`, asked by the views, the side bar, the tabs and the desktop); from another program the list of files is asked for once a drag, so its first moment may still show a copy. **F3** a number on the picture.
  Found: a row dragged in Details was a black bar; a drop beside the rows did nothing there.
- **F4** `kiteui.key_text` and `kiteui.menu_keys`: Enter, Ctrl first. Only Files had GTK name its keys; new menus from a model go through it.
- **F5** the choice and its order survive every view; sorting puts the rows there are in another order (5,000 files: 220 -> 28 ms, all chosen 280 -> 100 with a load of 14). **F6** dark outline in high contrast (icons, tiles, tables). **F7** an empty file is what its name says.
- **P1** one copy of the pixels, not two: 230 -> 90 ms for 24 megapixels. What is left is that copy: it has to be made before the next stroke. **P2** Paint asks. **P3** the dialog comes back behind its Preview with all that was chosen; the column has a name.
- **L2** the folders of a new account are English (`xdg-config/autostart/xdg-user-dirs.desktop`), GTK's own words in KiteOS's programs too. An account that has Dokumente already keeps that name on the disk: the side bar, the path and the tab say Documents, GTK's dialog to open a file and the list of the home folder say Dokumente
  (renaming somebody's folders would break what points to them).
- **L3** 1.000 is a thousand where the comma is the decimal mark, so 1.125 typed with a point is 1125 there, as the line below shows at once; the number pad's point is the decimal mark.
- **G1** the view tells its accessible that it goes. **K1** a length that is not true is cut at the block's end or the Exif is left out. **J1** Undo and Redo look whether the thing in the Trash is still the one they mean.
- Looked at: names over the real AT-SPI bus, also of a window that is closed meanwhile; Screenshot with 33 megapixels (40 MB): 42 ms at most.
