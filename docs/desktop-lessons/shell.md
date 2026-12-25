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
