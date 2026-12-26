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
| `checks.LAPTOP` | no picture may speak of a mouse, a click, a taskbar, "this computer" |

## Decided on the way
- Notes is in the image: a call, Paint and the first start lead to it. With it and Firewall there the step "Get some apps" has nothing to offer and is not shown.
- Paint is not in Start on a phone: it only led to Notes and Preview.
- Notes brings `git`, Files' network folders `openssh-client`, Preview readers for AVIF and HEIC.
- What rings has a card nobody can clear; a tap on it opens its page.
- Notification numbers are never given out twice, also over a restart.
