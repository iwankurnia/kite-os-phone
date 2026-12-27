# Second auditor (uses everything), 26 December 2026

Findings as they came, mended at once by the main session (each repeated in the sandbox desktop):
1. A quick flick up or down in an open folder dragged the app under the finger: any quick slide in the folder is taken now, only a held app drags.
2. A double click on a folder's card started the app that came up under the pointer: presses within the double-click time after opening do nothing.
3. The panel lost its frosted glass when it was made again (renaming, dragging): it keeps it.
4. A press beside the panel while its name was typed: saved, and the folder opened again: it stays closed.
5. A name another folder has was silently not taken: "Work 2".
6. The search box and the foot close an open folder too. 7. High contrast: Launch All has the dark outline.
9. Clock: "Wake the computer" is a check box, as its neighbour in a dialog with Save.
12. The login page empties the password box and the last error as it goes dark.

May wait, not mended: 8 (an alarm's card covers the lower half of Quick settings while it rings: it must be seen), 10 (a new folder is no undo step; undoing a continued copy takes back only what Continue copied; no redo),
11 (after a jump into the middle of a subtitle it shows from the next one on; older than this release).

More, mended the same way:
13. Text Editor's Reload threw unsaved words away without a word: it asks. 14. The tabs come back in their order, with the right one in front. 17. Ctrl+Z with nothing to undo says nothing in the log.
15. A pattern that takes for ever in a log's search ends after a second ("This pattern takes too long").
16. **A question in one KiteOS app froze all the others** (kite-apphost has them in one program; older than this release, but Screenshot's and Text Editor's new questions made it an everyday thing): each window has a window group of its own.
18. **The key that lights a dark screen was typed**, into the password on the lock page (and that counts as a wrong one now), into the text in an app: kite-power-key keeps it to itself while every screen is dark; volume, play and brightness work.

# The audit of use of 2026.12.21 (26 December 2026, evening)
A fresh auditor used everything new, at 1c06f40a. Mended, each seen again on a desk:
- **Preview on a full disk** showed GLib's raw error and no "Delete for ever" (`kiteapps/common.to_trash`: writing the note of a file in the Trash fails with GLib's file errors, not GIO's).
- **The first notification of a session lay over an open Quick settings:** the window of the cards did not exist yet when the room was told (`notify.step_aside`).
- **The proxy's words were at the top of the page,** its row at the bottom; they stand under the row now. **The next document had the last one's copies and page range.** **The window "Printing" took the keyboard,** and a space cancelled the print: a notification now.
- **Text Editor and Notes said nothing after a print;** all say now which file was made and where. **"proxy" and Enter in Start** opened Settings where it last was. **Do not disturb hid the answer** to a refused Restart (`x-kite.answer`).
- **Sound page:** the first step louder after opening it did not unmute. **Proxy form:** says what belongs in the field, and takes no name with a port.
- May wait: focus after a dialog that was brought forward (compositor); "Everything else is backed up" beside a folder that is kept on the same drive; two spaces in some printers' names; the print preview has its original's title; a subtitle under the control bar while paused.
