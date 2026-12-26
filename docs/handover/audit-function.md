# Hand-over: the last audit, function (`wip/audit-function`), 26 December 2026

List and results: [../FUNCTIONS.md](../FUNCTIONS.md) and [../functions/](../functions/). For the owner: [../FIRST-DAY.md](../FIRST-DAY.md). By reading, by touch in the running session and in the image; nothing has run on the phone.

## How it went
Four areas by four helpers, each its own branch (`wip/audit-function-calls`, `-settings`, `-apps`, `-shell`, all merged here); the whole days, the seams, the image and this page by me. Two helpers were cut off by the
usage limit; their lists and commits were complete but for a second look at the browser.

## New tests
| | |
|---|---|
| `tests/mobile/together/rings.py` (`tools/local run OUT --rings`) | a call, an alarm, a timer ring while the person opens shades, clears everything, goes Home, opens an app: only Answer, Decline, Snooze, Stop end them, and something always leads back |
| `does.py` with `does_calls.py`, `does_apps.py` | taps in every app, then the file, the service or the program |
| `tests/vm/otherwise.py` (Image, part `otherwise_done`) | a first start done otherwise and cut in the middle; every app of Start in German; a printer, a card, an installation, aeroplane mode |
| `together.py`, `asked_again`, `busy_start` (`tools/local run OUT --together again`) | an open app comes forward when it is asked for again; the shell starts whole on a compositor that is stopped for 4 and 10 s at each of its questions |
| `Session.swipe` in `inside.py` | a finger that waits for nobody, as a touch screen's: `drag` waits for each answer and is a long press on a busy machine |
| `checks.LAPTOP` | no picture may speak of a mouse, a click, a taskbar, "this computer" |

## Decided on the way
- Notes is in the image: a call, Paint and the first start lead to it. With it and Firewall there the step "Get some apps" has nothing to offer and is not shown.
- Paint is not in Start on a phone: it only led to Notes and Preview.
- Notes brings `git`, Files' network folders `openssh-client`, Preview readers for AVIF and HEIC.
- What rings has a card nobody can clear; a tap on it opens its page.
- Notification numbers are never given out twice, also over a restart.
- Safety options come after four seconds of Power and Volume up, not eight: without a shell logind switches the phone off after five.
- A question to the compositor, the bus or ModemManager that gets no answer in time is asked again and never kept as "no" (`wf.knows`, `wf.when_known`).

## Left, and why
- About one row in five of the lists was only read. With a service behind it that no machine has here: UDisks' formatting and checking, a real VPN, the hotspot, Bluetooth's file sending, ModemManager's own refusals.
- `kite-lock` has no check for a lock that hangs when the compositor is busy just as it locks (that lock only).
- Not there, and said so where one would look: night light (the display driver has no gamma table), printing from the browser, reading aloud what a finger touches, other alphabets on the keyboard, KiteOS in other languages.
- `tests/vm/otherwise.py` cannot show the udev rule that hides the phone's own partitions: QEMU's disk is no MMC. FIRST-DAY.md, step 30.
