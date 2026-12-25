# Hand-over: the phone's shell (branch `wip/mobile-shell`, 25 December 2026)

Read `docs/MOBILE-SHELL.md` first (what there is, how it is built, "Proven, and not"), then this page. Main is merged up to 1edd808c.

## State
The shell, lock screen, sign-in and first start work together with the gestures plug-in, the phone's keyboard, calls and media in the CI's compositor.
**On the image** (QEMU, run 51737624663 at 1ab7567e) the first start goes through by touch from "Welcome" to Home, the PIN signs in, a wrong one does not, and Home, Start, both
shades, Phone, Messages, Settings and Task view open; shell and keyboard come back after a crash, each once. That run was red for the faults marked "image" below and for four checks
of the charging screen, a fault of the test that main has mended since.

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
- **Image with this shell:** 51746022503 at d4294166 (branch `wip/mobile-shell-try`, a copy for a run beside others; delete it afterwards) was in its QEMU part at 14:45
  Jakarta time, not read yet. It does not have ce836941 (the keyboard stays with a question while an app opens behind it), so its password question may still be red.
- Green on the merged state: "Shell and motion" 51746736468 (ce836941), "Shell screens" 51746029731, "Phone screens" 51746032536, "KiteOS tests" 51746043205 (d4294166).
- **Written after them and not run anywhere:** 5eb5e055, the battery's warnings (`phoneshell/lowbattery.py`, two unit tests, screens `shell-battery*`).
- Pictures of an Image run: `gh run download ID -n image-report`, folder `vm`; or `gh run view ID --log | python3 tests/vm/pictures-from-log.py FOLDER`.

## Good to know
- `phonevm.py` knows where buttons are by numbers (logical 360 x 740): main button (180, 672), second (180, 616), dock y 668; PIN pad of the first start x 92/180/268,
  y 361/441/521/601; of the lock screen and sign-in x 84/180/276, y 319/407/495/583. When greetd shows nothing, the report has its journal.
- In software a tap right after a movement waits behind its last frames and counts as a long press: `s.caught_up()` first.
- `KITE_KEYBOARD_LOG=1` makes the keyboard say what it hears; `KITE_DEBUG=1` adds Wayland's text-input messages to `together.py`'s log.
- QEMU's network counts as wired, so the first start is online there.

## Next three steps
1. Read the Image run: `gh run view 51746022503 --log | grep -E "PASS|FAIL"`; report with "At rest", "What the shell says" and "From the PIN to Home". Look at the pictures.
2. Start Image (from `wip/mobile-shell-try`, brought up to this branch), "Shell and motion", "Shell screens", "Phone screens" on the branch's head; look at `shell-battery*`.
3. Report to the main session and merge; delete `wip/mobile-shell-try`.

## Open
- In the image run a swipe from Home did not open Start (it does in "Shell and motion"); the next run says from which state and what moved.
- Double tap to wake: left out, the reason is in `MOBILE-SHELL.md`, "Not there". Nobody writes the weather and event lines on Home yet.
- `indexer`, `backup` and the battery percentage's switch (Settings, on `wip/audit-system`) have not been seen together on a screen.
- Never tried: the real phone, 60 pictures a second, power key, torch, vibration, a SIM card's words, the camera's shutter by a real volume key.
