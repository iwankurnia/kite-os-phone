# Hand-over: the phone's shell (branch `wip/mobile-shell`, 25 December 2026)

Read `docs/MOBILE-SHELL.md` first (what there is, how it is built, "Proven, and not"), then this page. The branch at 96abf4d7 is on main; what follows is after it.

## State
The shell, lock screen, sign-in and first start work together with the gestures plug-in, the phone's keyboard, calls and media in the CI's compositor.
**On the image** (QEMU, run 51768489490 at 427e428e) every check of the shell passes: the first start by touch from "Welcome" to Home, sign-in with the PIN and not with a wrong one,
the Welcome picture, Home, Start by a swipe and its search, both shades, Phone, Messages, Settings, Task view, shell and keyboard back after a crash, lock and unlock, a password
question that takes the PIN. No unit has failed. The one red check of that run is the charging test's own question, corrected on main in da6e588d.

## After the merge: seven points of the second look
| Point | What it is now |
|---|---|
| "Sound Recor…" in Start | two lines for a long name in Start, `X-KiteOS-Short-Name` for its short form (the recorder has one) |
| "Enter your password" over the number pad | "PIN" where it is one, "this phone" for "this computer"; "run the program “id” as an administrator" (`PhoneDialog.said`, `polkitagent.Prompt.said`) |
| Camera alone on the lock screen | Phone at the left where there is no torch |
| Task view's empty place at the bottom left | meant so, the newest is always top right; written in MOBILE-SHELL.md |
| Plain colour between "Welcome" and Home | the picture stays for up to a minute on a phone (`KITE_COVER_LIMIT`, kite-splash `--limit 60`); 12 and 15 s on a laptop as before |
| Alarm on the sign-in screen | `kiteclock/door.py`: snooze and stop, no name; one way with and without an encrypted home (agreed with `wip/encryption`) |
| Lock and unlock frame by frame | `tests/mobile/together/film_lock.py` with the camera `kite-reel` |

Found on the way: the sign-in screen never went dark, a phone that restarts in the night was bright until the morning: `phonelock/dark.py`.

## Three touches that failed now and then on the image
None was lost. What the compositor's new log says (`kite-mobile/touches`: when each finger came by the touch screen's clock, how late it was heard, who got it):
| Seen | Cause | Mended |
|---|---|---|
| a tap in the dock opened the app's menu | the compositor was busy, the lift was heard 977 ms late, and GTK's timer for a long press ran out in the shell first | `kitemobile/hold.py`: the compositor is asked before a long press counts (Home, Start, the kit's lists, the keyboard's accents and Backspace, Terminal) |
| a tap into the search opened no keyboard | the field got the focus more than 0.6 s after the tap | `kite-keyboard.cpp` asks again for five seconds, until the next touch |
| "home" did nothing (0 of 20 in run 51788498818) | `wf.call` hangs up after 0.7 s, and the compositor never reads what was asked | `wf.Line`: one connection that stays, an order waits its turn (`Mover`, kitelife's chips) |

`tools/local run OUT --slow 20` repeats them, also with the shell or the compositor stopped (SIGSTOP) for up to 1.5 s: 20 of 20 each, 0 of 3 before. On the image: input `touches` of the Image workflow.
**The lock in main's image run 51788932069** was the test: after a minute without a touch the screen is dark, and deaf to fingers. It presses the power key first now.
**The lock on the laptop** (`--locks`): the compositor's shared memory grows by 10 MB with each frame of a lock surface until the container kills Wayfire; explained and mended on `wip/audit-kit` (kite-damage does not watch lock surfaces).
**`kite-call-screen.service`** was started for ever before the first sign-in; it has a condition now, and kite-callsd asks for it again when the shell comes.
**`plymouth-start.service`** failed once (51788932069), cause not known; the image test now prints the journal of every failed unit.

**What may not be written down** (found by the audit in this very log): it is off on a phone, any program of the owner's could read numbers and PINs out of the places. It is kept only while
`/run/kite/touch-log` exists (root makes it; the tests do), and never holds a touch on the lock screen or the keyboard. `kite-keyboard/taps` tells no places at all, and nothing, not even that there was a touch, of
the keyboard and the lock screen: the time from key to key is a part of a PIN. The sign-in and the first start run in cage, which has neither. The shell, lock and sign-in print no digits, counts or times of keys.

## The button and the dark screen (26 December)
| Fault | Mended |
|---|---|
| A program that keeps the screen awake begins in the dark, and no press lights it (Wayfire's idle plug-in heard no input under an inhibitor) | `kite-power-key` lights it itself; `patches/wayfire/17` (kite-wayfire +kite4) |
| The end of a video lit a dark screen, and it stayed on until the next touch | the same patch |
| While the shell was down logind would have slept at the press that lit the screen (read, not seen) | `70-kite-phone.conf`: logind leaves the button alone; the sign-in asks for sleep itself (`phonelock/dark.py`) |

`tools/local run OUT --power 20`: Home, keyboard, app, an app that fills the screen in the dark, call, locked, shell dead, shell just back; darkened by the button and by the idle time: 20 of 20 each, on main with
fresh plug-ins (26 December). Lit within 10 ms of the press. The other way round, locked and lit: 20 of 20 dark, and they stay so. The dark screen in main's run 51822406006 was the test: that machine had no button.
**The three touches on the image:** 20 of 20 each (run 51822719026).

**Only an Image run can show, not seen yet:** the patched Wayfire as a package, the logind file, the button on the sign-in screen, an alarm stopped twice there.

## Found and mended on this day, by running it for the first time
| Fault | What it did |
|---|---|
| PAM guard with `default=die` (`pam/kite-phone-guard`) | greetd opens its page's session without a password check, `pam_exec` says "ignore" to `pam_setcred`, and that was a refusal: neither first start nor sign-in on the image. Test: `tests/mobile/pin/real.sh` |
| The calls' empty overlay over the lock screen | `show_all()` made it visible: nobody could unlock the phone. Test: `locks.py`, `seen()` |
| A question lay over the keyboard | nothing could be typed into a password question |
| No taps told on the shell's own surfaces; a gesture's lift taken for one | Start's search did not open the keyboard; Back opened it again |
| Back and Home did nothing over a card | `question()` in `kite-motion-phone.hpp` |
| `cover.ready()` was never called | after each sign-in its picture would have stayed for twelve seconds |
| A field's purpose came with its first key | letters instead of the number pad; `kite-keyboard/field` |
| Phone's emergency page without title and Back on the lock screen | `emergency.PhonePage` |
| Image: no "Welcome" picture, `cover.compose()` wants the laptop's card | the screen was black after the PIN until Home stood |
| Image: an app that opened behind a question took the focus from it | the question for the password got no keyboard; `question_view()`, `focus_behind()` |
| Image: a mouse pointer in the middle of the screen; the last symbol of the sign-in's bar on the edge | small |
| The ring button showed the old mode, "wait for Wi-Fi" on Wi-Fi, uneven symbols in the power menu, words under the cards in Task view | small |

## Runs
- Image 51768489490 (427e428e): see "State". "Shell screens" 51767357441, "Shell and motion" 51767353215, "KiteOS tests" 51767366503 green at d3a149e0.
- "Phone screens" 51767362407: 0 findings in all pictures; red for the memory of Settings > Troubleshoot, which main has too.
- The sign-in screen's call: `tools/local run OUT --lock signin`, green on the laptop.
- **Not run since d3a149e0 / 427e428e:** the sign-in card's margin, the keyboard after a call (`Screen._call_shown`), the merges of main after 427e428e, and `tools/local`'s new
  `--together` and `pin`. The compositor's plug-ins have not changed on this branch since then. To run: `tools/local plugins`, then `pin`, `run OUT --together`, `screens OUT shell-`,
  `run OUT --lock`, or `round OUT` for everything.
- At rest on the image: shell 85 MB, keyboard 47 MB, Wayfire 203 MB (software drawing); the shell is not among the 22 that wake up most.
- Pictures of an Image run: `gh run download ID -n image-report`, folder `vm`; or `gh run view ID --log | python3 tests/vm/pictures-from-log.py FOLDER`.

## Good to know
- `phonevm.py` knows where buttons are by numbers (logical 360 x 740): main button (180, 672), second (180, 616), dock y 668; PIN pad of the first start x 92/180/268,
  y 361/441/521/601; of the lock screen and sign-in x 84/180/276, y 319/407/495/583. When greetd shows nothing, the report has its journal.
- In software a tap right after a movement waits behind its last frames and counts as a long press: `s.caught_up()` first.
- `KITE_KEYBOARD_LOG=1` makes the keyboard say what it hears; `KITE_DEBUG=1` adds Wayland's text-input messages to `together.py`'s log.
- QEMU's network counts as wired, so the first start is online there.

## Open
- Double tap to wake: left out, the reason is in `MOBILE-SHELL.md`, "Not there". Nobody writes the weather and event lines on Home yet.
- `indexer`, `backup` and the battery percentage's switch (Settings, on `wip/audit-system`) have not been seen together on a screen.
- `plymouth-start.service` failed in one Image run (51788932069): of no matter any more. The start screen is uniLoader's and kite-splash's, plymouth is masked on phones (`image/check-rootfs.sh` and `tests/vm/phonevm.py` look at both).
- The sleep at the sign-in: done on `wip/signin-sleep` ([signin-sleep.md](signin-sleep.md)); the button only darkens the page there.
- **Only the phone can tell:** whether the button, the torch, vibration and the volume keys arrive at all; whether a wake from real sleep lights the screen as quickly; whether black costs as little as said; how
  long "Welcome" stands; whether anything is busy for half a second in daily use (`touch /run/kite/touch-log` as root, then `kite-wf call kite-mobile/touches` says how late each touch was heard); 60 pictures a
  second; a SIM card's words; an alarm after a night of sleep.
