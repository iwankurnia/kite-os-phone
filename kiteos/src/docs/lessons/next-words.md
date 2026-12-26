# Words, times and printing (26 December 2026, branch claude/next-words, for the release after 2026.12.20)

- **Printing** (`ui/kiteprint.py`, for every app): GTK's dialog, pages drawn one at a time on a thread of their own, each turned to suit the paper, real size unless it is larger than the paper; own tab in the dialog for the size;
  errors in words; a window that is closed meanwhile does not take the print with it. Preview (PDFs as vectors with turned pages and unsaved markup, a PDF with a password that is open, pictures with their edits, 300 dpi at most), Text Editor
  (GtkSourceView's compositor on a copy in light colours: name and page numbers over it, wrapped, tabs), Notes (a notebook or one page, paper colour left out unless dark), Paint moved to it.
  Tried: into PDF files read again by Poppler (tests/shell/test_print.py), dialogs, menus, Print to File, the Preview button and a refused folder in the sandbox desktop, light and dark, text 1.25. 500 pages: 2.1 s, the window held up 79 ms at most, 45 MB more.
  **Not tried: any printer, CUPS in the dialog, a stack of paper sizes, a touch screen.**
  - GTK's own "Preparing" window is off: its Cancel is not told to the app, and GTK takes the paper away while the drawing thread is still at it (a crash). `kiteprint.stop()` and `_Progress` instead. While a page is drawn GTK asks again and again whether it is
    done: one core, only during a print.
  - The dialog's Preview button started evince, which KiteOS does not have. It makes a PDF in the session's own folder and opens it in Preview now. For an encrypted notebook or PDF that copy is readable by the person's own programs, in memory, until the sign-out.
  - "Print to File" offers "<name> (printed).pdf": with the name alone, a PDF was offered to be written over while it was read.
  - GtkSourceView prints only the first page of a line of hundreds of pages (packed JSON): such lines are cut into 2,000 characters, without syntax colours (a minute otherwise).
- **12 or 24 hours** (`ui/kitetime.py`): read once, followed when it changes. Files (an open list follows at once; the date column has room for "Yesterday, 12:48 pm"), Preview, Sound Recorder, Storage, Backup, Notes, the Phone app, Machines; found besides: PDF details in Files,
  the system log and Night light in Settings, build and container details in Machines. Names of files and snapshots, logs and the problem report keep 24 hours. Tried: tests/shell/test_clock_format.py (it also names a new hand-written "%H:%M"), Files in the sandbox.
  Not looked at: the pages of Phone and Machines with 12 hours; apps other than Files show it when they next write the line.
  **kite-notes, kite-phone and kite-machines need the kite-shell that has kitetime and kiteprint: raise their Depends.**
- **Terminal, Ctrl+click:** a mail address was not even noticed (only http and ftp were). Mail addresses and links that programs make (OSC 8) open now, and when nothing opens them it is said. A prompt (me@computer:) and git@host:path are left alone. Tried: tests, and a real Ctrl+click on a mail address in the sandbox; an OSC 8 link was not clicked.
- **Video, a jump into the middle of a subtitle:** files beside the video and .mp4 were right already; Matroska's demuxer sends a line only when its start is passed. After a jump, once, a second demuxer without decoder reads the ten seconds before (`kiteapps/subline.py`, 0.02 s for a small file, 3 s at most).
  Tried: a made .mkv in tests and in the app. Not tried: a real film, picture subtitles (never shown), .ass styles, a slow network drive. A line that has been on for more than ten seconds is found only if the picture there begins earlier.
- Battery: nothing new runs by itself; a jump in an .mkv reads about 10 MB more.
