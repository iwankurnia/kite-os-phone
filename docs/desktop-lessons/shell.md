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
