# What KiteOS on the phone offers, and whether it does it

The last audit of function, 26 December 2026 ([AUDITS.md](AUDITS.md)), by people who wrote none of it. The bar: **nothing that is offered fails, and nothing is offered that does
nothing.** The list is made from the code and the pictures, not from the documents. **Nothing here has run on the phone.**

| Area | List | Rows | Mended |
|---|---|---|---|
| Phone, Messages, Contacts, Clock, the SIM card, the screens of a call, emergency calls | [functions/calls.md](functions/calls.md) | 104 | 36 |
| Settings, Task Manager, Firewall, Drivers, encryption, updates | [functions/settings.md](functions/settings.md) | 120 | 24 |
| Files, Camera, Music, Video, Preview, Notes, Calendar, Weather, tools, sharing, App Centre | [functions/apps.md](functions/apps.md) | 165 | 33 |
| Home, Start, shades, tiles, cards, Task view, lock, sign-in, first start, keyboard, browser | [functions/shell.md](functions/shell.md) | 110 | 41 |

A row says how it was tried and where its effect was looked for: a file, a service, a D-Bus call, a process, the next start. "read" means that somebody followed the code to the line that has the
effect and that no test does it; about one row in five has only that. A row with only the phone's word is on [FIRST-DAY.md](FIRST-DAY.md). "**used**" (since 27 December 2026) means that the real service runs behind the page in a test machine and its effect was looked at where it happens: a guest on the hotspot, a file on the card, a server's log ([handover/services.md](handover/services.md)).

## How to try it again
```bash
tools/local run OUT --does [WORDS]     # taps in the running apps, then what was asked, written or started
tools/local run OUT --rings [call|alarm|timer|own]     # what rings, while the person does something else
tools/local run OUT --together         # the shell with the gestures
gh workflow run image.yml --ref BRANCH -f only=otherwise_done      # the real system: a first start done otherwise, every app, printer, card, installation
```

## Between the parts
Where each side thought the other did it. Each is mended; the lists have the details.

| | What a person met | Who did not do it |
|---|---|---|
| critical | "Mobile data" off in Quick settings: no call and no text came in any more | the tile used NetworkManager's switch for the whole modem, Settings its own connection |
| critical | High contrast in the dark: titles and the switch itself could not be read | GTK's theme changed, the kit's own colours did not |
| high | "Refuse hidden numbers" refused everybody | the modem says that it rings before it says who |
| high | Notes was offered in a call, in Paint and at the first start, and was not in the image | nobody had put it on the list of packages |
| high | A call or an alarm that was left with a swipe Home rang on, and nothing led back to it | its page and the shell each thought the other would |
| high | Automatic security updates: a switch at the first start that nobody read. Less movement: the same | first start and session |
| high | The phone turned its picture whatever "Auto-rotate" said | the laptop's rule for tablets |
| high | Print, "Save to Files", Copy of a file in the share sheet | Preview has no such option; nobody saved |
| high | Printers never appeared; a memory card stayed shut after a start | the laptop's taskbar and views, which do not run here |
| high | A notification from before a restart: its buttons and a written answer went nowhere | the service forgot which was whose |
| high | A phone that was busy at the sign-in had no gestures, no Task view and a power button that did not lock, until the next restart | "no answer in two seconds" was read as "there is none" by the shell, the power button, "Not responding", sticky keys, the keyboard's taps, vibration, and by the calls service about the modem. Test: `together.py`, `busy_start` (the compositor stopped for 4 and 10 s at each question) |
| high | An app that is open already and is asked for by a notification or a service: nothing to be seen | the app asked the compositor without a touch's token |
| medium | "Rarely" at the first start was saved as a word kitelife does not know | two spellings |
| medium | Short date, night light, proxy, layouts, text size in Task view: written, and read by nobody here | |

## Whole days
| Day | How | Result |
|---|---|---|
| A first start with everything chosen otherwise: German, a name that is not "sam", back from the PIN, the battery out in the middle | Image, `otherwise_done` | ok: goes on where it was cut, everything chosen is found again; also a printer, a card, a backup onto it, an app from the network, aeroplane mode |
| A call, an alarm, a timer, and meanwhile: both shades, "Clear all", another app's message, the power menu, Home, Task view, another app | `rings.py` | mended, see above |
| A call during another call, during music, with the screen dark, on the lock and at the sign-in | calls' `test_service.py`, `lock/try.py`, `power.py` | ok; music pauses and goes on |
| An alarm at night with Do not disturb and in aeroplane mode, with a restart in between | `test_clock.py`, `lock/try.py`, the image | mended: Do not disturb stayed on for ever after a restart |
| A photo: taken, edited, shared, deleted, brought back | `does_apps.py` | ok |
| A full storage | `test_audit.py`, `test_clock.py`, `test_service.py` | mended: nothing could be deleted; Contacts said nothing |
| A flat battery: 20, 10, 5 % | rules | ok |
| Ten apps and more, little memory | `tests/life/vm` | ok |
| A wrong clock, another time zone, 12 hours | `test_clock.py`, pictures `*-12` | mended: 24-hour times in many places, no AM and PM on an alarm |
| No SIM card, one with a PIN, one that is taken out | `test_service.py` | mended: after a restart nothing said that the card is locked |
| Other languages | `every_app` in German; `test_offers.py`, `does_apps.py` | mended: App Centre and pulled-out headphones read English words. KiteOS itself is in English, and says so at the first start |
| Two months without a restart | read: every file that is written | mended: `shell.log` and `session.log` had no limit, downloaded packages stayed. The journal has 64 MB, the browser's history 180 days, small pictures 8,000, notifications 200, old kernels go with the next update |
