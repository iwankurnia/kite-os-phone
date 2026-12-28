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
| `wip/audit-final` | the last, small round: what audit-last, services, laptops-24 and web-apps changed; from the image for the first start to the usual one | **merged**: `handover/audit-final.md`: 1 high (a call for help's second way), mended and read by the main session |

## Seen in the image's test, cause not found (27 December, 12:00)
- ~~Settings did not show its window~~: KiteOS's own fault, mended (`wip/slow`): an open app asked a busy compositor once for the front; and the small apps' process was paused in the middle of opening one (Screenshot).
- ~~"The new PIN signs in" waited too long for Home~~: the test typed the PIN before the page asked for it. Both: `handover/slow.md`.
- ~~The compositor dies now and then~~, three times seen (52092111093, 52137245690, 52173737487): wlroots closes a file twice when Xwayland ends, and the second time it is the compositor's own
  (`handover/sanitise.md`). Mended by Wayfire's patch 41 (kite-wayfire +kite9), and Xwayland is no longer woken by the look through GStreamer's plug-ins. The third death had this trace; the two before left none and only look alike.
  Closed on 28 December: otherwise_done #31 to #36, the whole image and seven second starts, none with a death.
- **An alarm that did not ring, once** (28 December, 52197270308, before the first sign-in): the clock chip woke the phone ten seconds before it, and it fell asleep again some ten
  seconds after its time, before the ring held it awake. A hole that can do this is closed (2e401817d: the late answer to an attempt to sleep that was given up was written over
  "an alarm rings"); **that it was this one is not proved**: the run's record left out who ordered the sleep. Five second starts since, all rang; the test now writes down who sleeps when.
- ~~The first-start image's ssh waited for itself~~ (`kite-ssh-hostkeys` came before ssh.socket and after all sockets): systemd left one of them out. Mended in 2e401817d; the image's test looks for such circles.
- "A swipe up leads Home" ends in Task view now and then on the test machine, which hears the finger's lift a second late (52208000760): slowness, not the gesture.
- An X11 program that comes in the very moment Xwayland ends is turned away ("connection reset"); asked for again it starts. wlroots' and Xwayland's own, seen by the tests' made-up programs a few times in a hundred.
- ~~The film `turns`: one frame in mid-turn 10° the wrong way~~: the measure, not the turn (`handover/audit-final.md`).

## Only the phone can tell
Each hand-over has its list; `FIRST-DAY.md` puts them in order.

## Cannot be fixed, or not without a price that is too high
- **Calls over 4G (VoLTE)**: Samsung's part for it is closed, and nobody has written a free one for this modem. Calls need a 2G network.
- **The fingerprint reader** works only through Samsung's closed program in the phone's secure part, which Linux cannot start.
- **Picture messages (MMS)**: the modem has one way into the internet at a time, and MMS wants a second. Said on the screen.
- **Six digits do not stop an expert** who has the phone and its storage (`ENCRYPTION.md`; the owner's decision: one PIN for all).
- **The radio, sound and power chips run Samsung's own software**, at the latest from 2023 (March 2026 with NEE's firmware), and get no more mends. What they say to Linux is copied and checked.
- **The rescue mode and TWRP** let somebody who holds the phone change its system, which is not encrypted (the files are). After the phone was in other hands: `ENCRYPTION.md`.
- **A program installed as a package** may do what its owner may: read, speak to the compositor, use the passwords' keyring. Only an app from Flathub or a site is in a box.
- **While one page films with a yes**, another page that has taken over its process could film, too: WebKit has no way to part them.
- **YouTube's films without adverts** were never seen to play: YouTube asks GitHub's machines to sign in. **Netflix, Disney+, Spotify** need a part that this engine does not have.
- **A site's message sent by its worker alone** comes under the browser's name: WebKitGTK does not hand it out.
- **"Stay connected" does not keep the phone awake**: asleep, it looks once an hour at least. More would empty the battery (`WEBAPPS.md`).
- **PDF forms and signatures in the phone's Preview**: shown, not filled in. What it would take: `handover/laptops-24.md`.
- **KiteOS speaks English**; the words of a screen reader for the keys, right-to-left languages and other alphabets on the keyboard come when somebody needs them.
- **Reminders of the calendar between a restart and the first PIN** wait for the PIN (the calendar is encrypted). Alarms ring.
- An X11 program that comes in the very moment Xwayland ends is turned away once.
