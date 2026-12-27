# Audit: lock, login, setup, installer, power, recovery (area "system")

## Looked at, and mended
- Lock and login: a long message, or a long word in it, made the card wider: it wraps in the card's width, five lines at most.
- Lock and login on low screens (853 x 480, 1024 x 600; larger text): with the on-screen keyboard up the card lay over the corner buttons and
  left the screen, and what is playing lay over the card. `Screen.place_card()`: the picture goes first, then what is playing, then the small clock.
- Login: only the first nine people were there. All are, in a list that scrolls and never reaches the card or leaves the screen.
- Login: nothing said that Caps Lock is on.
- Lock killed together with its watcher (`killall kite-lock`): the screen stayed locked for ever with nothing to type into. kite-powerd starts it
  again (`covered.left_locked`). Page alone killed: back after 0.5 s; frozen: back after Ctrl+Alt+Delete (as designed).
- The lock's first picture (phone project's motion.md 5): not reproduced here in 10 of 10 locks over four windows, with and without the fade.
- Login: a wrong code was called a wrong password; High contrast drew a second black box round the people and Accessibility.
- Rig: `tests/desk/login.py` (the login page with a pretend greetd and any number of people), the lock screen's password in the desk is "kite"
  (`probe/pam.py`), lock windows have a place, so `desk click/check` work on them.
- Ctrl+Alt+Delete card: on low screens or with large text Restart, Shut down and Cancel were off the screen; the choices scroll now.
- Shell killed (kill -9) or frozen (SIGSTOP): comes back by itself with a notice, or through Ctrl+Alt+Delete > Restart the desktop; apps stay.
- First-start setup:
  - Wi-Fi page: the list is read again 6 s after the page opens and at each network change; that selected the half-typed password, so the next
    key wiped it. The box keeps the keyboard and what is in it.
  - The card was larger than any screen below about 1090 x 620 (Next off the screen on a low one, and with the on-screen keyboard up). It fits down
    to 720 x 1280 and 853 x 480, pages scroll, what has the keyboard stays in sight. `test_the_card_fits_every_screen`.
  - An error was cut to one line beside the buttons; it wraps. "Larger text" left out the titles, the explanations and the errors (px sizes).
  - "Looking for networks…" stayed for ever where there is none. The eye in the password box did not change. Escape leaves a chooser.
  - "Ticked ones suit this computer" beside switches: "The ones switched on ...".
- Installer (new installations only: it is on the ISO): on a low or narrow screen the card covered Restart and Shut down or left the screen; it keeps
  its place, the side scrolls, words follow the text size. `KITE_WALK_SIZE=853x480` for tests/installer-app/walk.py.
- Full disk: `kite-lock` locked but its message could not be printed, so it reported "could not be locked" after 20 s and sleep waited for it; an
  unlock could end with status 120, which the watcher takes for a crash. Printing in the lock, its watcher and the shell cannot fail now
  (`kiteshell/quietlog.py`). The session's log reader ended on a full disk, after which printing ends programs (SIGPIPE); it keeps reading.
- A home that cannot be written to: `exec >>log` ended kite-shell-guard and kite-session (no taskbar, no session).
- Damaged settings (every file in ~/.config/kite junk, NULs or empty: `desk up --damage junk`): a damaged wayfire.ini was never rebuilt, so the
  desktop had nothing in it; idle, sound, brightness and sign-in choices ended their programs. Now KiteOS's own values.
- Screenshot on a full disk: said nothing, or left half a picture.
- Night light: two quick changes in Settings left two programs, the older one in force.
- Screen-share picker: three or more screens made the card wider than the screen; tiles have names for a screen reader.
- Lock: a key brought the sign-in up in 5 frames of 45 ms; the card's shadow was drawn afresh in each. Kept now: 12 frames of 6 ms, none late.

## Looked at, nothing found
- Idle: dims, locks, a key brings the card, unlocks (LOCK_AFTER=8 in the desk). Crash notice, kite-desktop-restart: read, and used in the desk.
- Login by keyboard alone (Tab order, Enter, Space, Escape), two steps, High contrast, Larger text; all names, also Arabic, Chinese and an emoji.
- On-screen keyboard at 853 x 480 with text 1.25, dark; screenshot notice; Settings, Files and Text on a full disk.

## Left, and proposals
- Not to be tried in the desk: PAM's real answers (setuid), a finger or a face, real sleep, greetd and kite-cage, gamma (night light) on a real screen.
- Compositor (kite-wayfire, session-lock): when a lock page dies, Wayfire shows its own yellow explosion for the half second (or 10 s, after many
  crashes) until the next one is there. A plain picture in KiteOS's colour (PLAIN in kitelock/ui.py) would frighten nobody.
- Compositor, motion.md 5: not reproduced here; the one line (damage the output when the lock surface gets its size) does no harm.
- Installer: with a blue accent the two halves of the share-the-disk bar are nearly the same blue (Windows is always #3a7bd5).
- `kite-shell-config set` on a full disk ends with a traceback; Settings could say that the disk is full.
