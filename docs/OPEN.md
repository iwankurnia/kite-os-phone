# Everything still open, in one list

The owner, 27 December 2026: "Do fix all finding so far, I want everything fixed before go to phone". Collected from every hand-over, audit and "Not there" in this
repository. A point leaves the first table only when it is merged and tested; its hand-over then says how. No release, nothing flashed.

## To be fixed now
| Track | Points | State |
|---|---|---|
| `wip/laptops-21` | our copy is KiteOS 2026.12.22; the list of `handover/from-laptops.md` is done | `handover/laptops-21.md` |
| `wip/smooth` | the first swipe after a start hitches; Home's pages send a third of the screen a frame; a letter in Start's search lays all out anew; first visit to a tab 90 ms; a call over an app shows it around the edge for a quarter of a second; the search field with reduced motion; a finger along the bottom that wakes the app beside it late; Wayfire's IPC loses words for a slow listener; `kite-power-key/screen-on`; `kite-lock` on a busy compositor | **merged**: `handover/smooth.md` |
| `wip/browser-rest` | printing; the camera as a source for an upload; downloads after a restart; a private film's name on the lock screen; the shell's share sheet; microphone and camera out of reach of a page that took its process over; a page with a film opens slowly; web app notifications as one chain; handlers for every file type; blockers' scripts (adverts inside films); the kit's page with `top` | **merged**: `handover/browser-rest.md` |
| `wip/kernel-rest` | night light by the panel's own colour engine (it has no gamma table, but Samsung's tables for this panel have a night mode); Bluetooth loops the chip can make spin; descriptors read from shared memory after the check (Wi-Fi, sound DSP); code nobody has read | **merged**: `handover/kernel-rest.md` |
| `wip/calls-rest` | a ringtone of one's own; countdowns that a set clock moves; two people's alarms and one clock chip; numbers in right-to-left text; an emergency number's note | **merged**: `handover/calls-rest.md` |
| `wip/passwords-audit` | saved passwords by somebody who did not write them; `kite-rest.cpp` and what the background's second audit changed; the rescue mode, now that the home is encrypted | **merged**: `handover/passwords-audit.md` |
| `wip/services` | what was only read, with real services: formatting and checking a card, VPN, hotspot, sending by Bluetooth, ModemManager's refusals, NetworkManager with modem and hotspot, X11 programs | **merged**: `handover/services.md` |
| `wip/media-rest` (after the laptops') | Notes paints its whole window in each frame of a scroll; typed words lost at a power cut; a screen recording that a power cut ends; edits of a PDF with a password; places in HEIC, WebP and PNG; a playlist called like a film | **merged**: `handover/media-rest.md` |
| `wip/enhance` | what is worth having beyond faults: research, then the best three or four (`ENHANCE.md`) | **merged**: `handover/enhance.md` |
| `wip/audit-new` | an independent audit of all that was merged on 27 December | **merged**: `handover/audit-new.md` |
| `wip/audit-last` | the round after `audit-new`: its mends, `enhance-2`, `slow`, the pages for the first day | **merged**: `handover/audit-last.md`. 3 high, so once more, small, when the two below are in |
| `wip/slow` | Settings and Home late in the image's test; the red ones of main | **merged**: `handover/slow.md` |
| `wip/enhance-2` | emergency information on the lock screen and at the sign-in, texts and calls from Android, QR codes, words on a screen that lies on its side, account names told to the keyboard | **merged**: `handover/enhance-2.md` |
| `wip/laptops-24` | our copy is KiteOS 2026.12.24; dates and decimal marks by region; a hotel's page in a window of its own; the sanitiser looks at our own Wayfire | **merged**: `handover/laptops-24.md` |
| `wip/web-apps` | web apps as on the laptops: a sign-in, a background and messages of their own (`WEBAPPS.md`) | **merged**: `handover/web-apps.md`, `WEBAPPS.md` |
| `wip/audit-final` | the last, small round: what audit-last, services, laptops-24 and web-apps changed; from the image for the first start to the usual one | ready to merge: `handover/audit-final.md` |

## Seen in the image's test, cause not found (27 December, 12:00)
- ~~Settings did not show its window~~: KiteOS's own fault, mended (`wip/slow`): an open app asked a busy compositor once for the front; and the small apps' process was paused in the middle of opening one (Screenshot).
- ~~"The new PIN signs in" waited too long for Home~~: the test typed the PIN before the page asked for it. Both: `handover/slow.md`.
- ~~The compositor dies now and then~~, three times seen (52092111093, 52137245690, 52173737487): wlroots closes a file twice when Xwayland ends, and the second time it is the compositor's own
  (`handover/sanitise.md`). Mended by Wayfire's patch 41 (kite-wayfire +kite9), and Xwayland is no longer woken by the look through GStreamer's plug-ins. The third death had this trace; the two before left none and only look alike.
  **Open until the image's test has gone round several times with it.**
- An X11 program that comes in the very moment Xwayland ends is turned away ("connection reset"); asked for again it starts. wlroots' and Xwayland's own, seen by the tests' made-up programs a few times in a hundred.
- ~~The film `turns`: one frame in mid-turn 10° the wrong way~~: the measure, not the turn (`handover/audit-final.md`).

## Only the phone can tell
Each hand-over has its list; `FIRST-DAY.md` puts them in order.

## Cannot be fixed, or not without a price that is too high
Filled in at the end, each with its reason.
- **PDF forms and signatures in the phone's Preview**: shown, not filled in. What it would take: `handover/laptops-24.md`.
