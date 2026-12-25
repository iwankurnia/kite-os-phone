# From the shell track

kite-os read at v2026.12.16. Best first. The code named here is in `kiteos/src/packages/kite-mobile/usr/lib/kite/mobile`.

## 1. Answer a message from its notification
- **What:** a "Reply" field in a notification, also an hour later from the list. Today a chat app's notification can only be opened.
- **Evidence:** built for the phone (`phoneshell/noteserver.py`, `noteshade.py`). Two parts: the capability `inline-reply` with the signal
  `NotificationReplied`, as KDE has it (Chromium and Telegram use it), and that a note stays alive for its sender until it is read or cleared: an
  app that has heard `NotificationClosed` takes no answer and no button any more.
- **In kite-os today:** `kiteshell/notify.py` has neither; a note ends for its sender when its card goes.
- **Change:** kite-shell, medium: the server's part is about 60 lines, the field in the card needs the keyboard. Risk: apps that count on
  the early close; tried with none yet.
- **How to check:** Telegram and a web app in Brave: reply from the card and from the list.

## 2. Guessing a password is slowed down in the login stack
- **What:** after five wrong tries a wait that grows to an hour, for the lock screen, `su`, `sudo` and administrator questions alike, kept over a restart.
- **Evidence:** `kite-pin-guard` with three PAM profiles, tested in CI with a real account and real PAM (`tests/mobile/pin/real.sh`).
- **In kite-os today:** only PAM's own two seconds for each try (`kitelock/auth.py`); nothing counts.
- **Change:** kite-shell, small; needed before a PIN could be offered on laptops. Risk: somebody else can make the owner wait by typing
  nonsense; root's programs therefore keep their own count.
- **How to check:** the same test.

## 3. The icons of a row look equally large
- **What:** a narrow icon (Phone) no longer looks smaller than a square one (Camera) in the tablet layout's dock.
- **Evidence:** `phoneshell/apps.py`, `even()`: size by filled area and outline together, place by weight, never cut off. Checked by code over all
  icons of the theme; the owner liked it on the phone's dock.
- **In kite-os today:** the dock draws every icon at one box size.
- **Change:** kite-shell, small, one function; the picture is made once per icon.
- **How to check:** look at the dock with Phone, Messages and Camera in it.

## 4. Permission questions in KiteOS's own cards
- **What:** "May this app use the camera?" from a Flatpak looks like KiteOS and not like a bare GTK window.
- **Evidence:** `phoneshell/ask.py`, class Access, about 40 lines on `org.freedesktop.impl.portal.Access`. Seen with a made-up question, not yet with a real Flatpak.
- **In kite-os today:** `kiteos-portals.conf` leaves Access to GTK's back end.
- **Change:** kite-shell, small. Risk: a question while the shell restarts is answered with "no".
- **How to check:** a Flatpak that asks for the camera.

## 5. The frosted wallpaper has a dark foot
- **What:** Mica and every frosted surface darken towards the lower edge of the screen, by a quarter in the last rows. A fault, seen where
  nothing covers the foot: full-screen Task view, the login page, a maximised window with the taskbar hidden.
- **Evidence:** measured in `mica.make()`: rounding leaves part of the last row of the small picture free, the backdrop colour stands there and
  the blur spreads it. With the default wallpaper at 360 x 740: 75, 143, 253 eight rows up, 57, 106, 184 at the edge; after the change even.
- **In kite-os today:** `kiteshell/mica.py`, `make()`: the same code.
- **Change:** kite-shell, two lines (EXTEND_PAD where the picture fills the screen) and a new `VERSION`, so that kept pictures are made again. No risk seen.
- **How to check:** `tests/mobile/test_shell_rules.py`, `test_the_frosted_wallpaper_has_no_dark_foot`; whether a given laptop's size is affected depends on its rounding.

## 6. The on-screen keyboard hears too late what a field is for
- **What:** a field for numbers or a PIN gets letters until the first key is pressed, unless the program happens to change the field in between.
- **Evidence:** seen on a password question on 25 December 2026. wlroots 0.18's `text_input_commit()` (`types/wlr_text_input_v3.c`) announces "enable" and
  no "commit" for the commit that enables a field; Wayfire's `input-method-v1` sends the content type only on "commit". Read in both sources.
- **In kite-os today:** the same plug-in and the same `kiteshell/oskwl.py`. What `kite-osk` makes of the purpose was not tried on a laptop.
- **Change:** kite-wayfire-plugins and kite-shell, small: `kite-keyboard/field` answers with the purpose, the keyboard asks once for each new field. Or one
  line in a kite-wayfire patch: `handle_text_input_v3_commit()` right after the context is made.
- **How to check:** tablet mode, tap a field of a dialog that takes numbers only.

## 7. An order to the compositor is lost when it is busy
- **What:** a click in the taskbar, Task view or "screen off" that does nothing now and then, on a slow or busy computer.
- **Evidence:** `wf.call` hangs up when no answer has come in time, and Wayfire then never reads what was asked. In the emulator "Home" was lost 20 times of 20
  (run 51788498818, 25 December 2026); a test shows it with a compositor that is busy for 0.6 s (`test_wf_line.py`).
- **In kite-os today:** the same `kiteshell/wf.py`; `taskbar.py`, `taskview.py`, `desktops.py`, `power.py` and `lid.py` give orders with `wf.call`. Its limit is 2 s there, not the phone's 0.7,
  so it is rarer; and the shell stands still while it waits.
- **Change:** kite-shell: `wf.Line` (one connection that stays; an order waits its turn, nobody waits for it) for orders, `wf.call` for questions.
- **How to check:** `kiteos/src/tests/shell/test_wf_line.py`; stop Wayfire with SIGSTOP for three seconds and click in the taskbar.

## 8. A short tap counts as a long press when something is busy
- **What:** a tap opens a menu instead of the app, a key its accents; Backspace takes more than was asked.
- **Evidence:** the program's own timer runs out before the lift is heard. On the phone's image the lift of a tap of 156 ms was heard 977 ms late; with the
  compositor stopped for 700 ms 0 of 3 taps were taps, after the change 20 of 20 (`tests/mobile/together/slow.py`).
- **In kite-os today:** one `Gtk.GestureLongPress` (`kiteshell/quick.py`) and the timers of the touch rules and the on-screen keyboard; read in the code, not seen on a laptop.
- **Change:** kite-shell and kiteui, small: `kitemobile/hold.py` asks the compositor for all it has (two round trips) before a long press counts.
- **How to check:** tablet mode, SIGSTOP Wayfire between touch and lift.

## 9. The words of a system question
- **What:** "An app wants to run id as an administrator" does not read like a sentence.
- **Evidence:** seen in the phone's picture of 25 December 2026.
- **In kite-os today:** the same line in `kiteshell/polkitagent.py`, `phrase()`.
- **Change:** kite-shell, one line: a program without an app's name is "the program “id”". `said()` lets a dialog use its own words (a phone's "this phone", "PIN").
- **How to check:** `pkexec id` in a terminal.

## 10. An alarm's screen waits for its sound, and a sign-in screen that never goes dark
- **What:** (a) after a start of the computer the first alarm shows only when GStreamer has looked at all its parts; (b) a laptop that restarts by itself stays bright at the sign-in.
- **Evidence:** (a) ten seconds in the emulator, measured by the image test; (b) `kite-cage` has no idle time, nothing else darkens it. Whether a laptop's lid or logind does was not looked at.
- **In kite-os today:** (a) the laptop's own ring (`clockring.py`) was not measured; (b) the same `kite-greeter` and `kite-cage`.
- **Change:** (a) window first, sound a quarter of a second later; (b) `phonelock/dark.py`: black over the page after a minute, a touch or a key ends it. On a panel with a backlight black
  saves little: there the backlight should go as well.
- **How to check:** (a) the first alarm after a restart; (b) leave the sign-in alone for a minute.
