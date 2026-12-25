# Hand-over: apps in the background (`wip/mobile-background`), 25 December 2026

What it is: apps off the screen pause after 10 s, check for messages together, end when memory is short; the phone sleeps with its screen
off. Read `docs/BACKGROUND.md` first: model, deadlock table, D-Bus interface `org.kiteos.Life1`, test plan for the phone.
Nothing has run on a phone.

## Done
- First part, **on main** (merge 772cb8af): `kiteos/src/packages/kite-mobile/usr/lib/kite/mobile/kitelife`, run by kite-powerd; plug-in `kite-rest`; tests.
- Second part, **only on this branch** (after 772cb8af), working together with the plug-in kite-mobile-motion:
  - `kite-motion-phone.hpp` lets a paused app go on (`wake()`) as a finger turns to it, touches its card, goes Back to it or throws it away;
    `kite-view-pid.hpp` is new. In the same file: a swipe along the bottom while an app is still opening finds the app before (it did nothing).
  - kitelife: the lock screen counts as covering the apps; `CloseAll` closes windows instead of ending programs; a kept card gets the app's icon.
  - Both `systemd-suspend` drop-ins about `wakeup_count` are gone (the image's could lose a call); kitelife alone writes the count.

## Half done
- The joint test: `kiteos/src/tests/life/vm/inside.py` (`phone_*`), `finger.py` (uinput finger), `shell.py` (stand-in shell), the step "Phone" in
  `.github/workflows/life.yml`. The stand-in shell had never started when this was written: `pkg-config` was missing in the machine, added in
  9c49c75a. So **not seen yet**: an app under a shade, the lock screen and unlock, and what follows them in that list (memory cards, Close all), whose
  failures so far may all come from the crashed lock test.
- `docs/BACKGROUND.md`, "With the gestures", needs the result.

## What the joint test has shown (run 51676205536, before 9c49c75a)
- Home and Task view: both apps pause after 10 s; cards show the last picture and "Paused".
- Icon of a paused app tapped: goes on after 0.8 ms, new frame after 8 ms. Card tapped: 0 ms, new frame 34 ms (finger up at 80). Back out of Task
  view: 17 ms, new frame 42 ms (finger up at 163). Quick switch: 17 ms with the finger up at 254 (the run before; its frame was not measured).
- A paused app's card thrown away: it hears of it and closes. On the way Home the app beside is not woken (one run of two, see the swipe above).
- Two apps ended for memory leave their cards. Dark screen: the touch screen is `inhibited`, the open app pauses sooner.
- kite-hang called nobody hung; the daemon had 0 wake-ups in 30 s at Home.

## Open faults and questions
- "KiteOS tests" 51729541084 is red: 5 failures in `tests/test-system.sh` about kite-update (`--add`, `--remove`, packages that replace others).
  This branch does not touch kite-system; the cause was not looked for.
- "Phone screens" was red on 1478191d (`test_motion.py`: the kit's roles against the protocol); after the merge of main the two tables agree.
- The kernel's own memory killer is often quicker than kitelife when memory goes fast (66 MB/s in the test). It chooses the same app, but
  that app is not asked to end first.

## Worth knowing
- QEMU sleeps to memory properly once per start (then the first wake-up is still noted), and never wakes from s2idle by its clock: hence one machine
  per way to wake up, and S3 instead of the phone's s2idle.
- `virtio-gpu` hangs Wayfire after a sleep; the standard VGA does not.
- A unix socket takes 278 unread messages, whatever their size. PipeWire 1.4 plays on beside a frozen stream.
- Ubuntu's Debian keys are too old for trixie: the test's system comes from Debian's container image.
- An app that opens behind another never "leaves" the screen: it needs its own start of the ten seconds (fixed, unit test).
- Pictures of the test phone: artifact "pictures" of "Background apps".

## Runs
- Last green "Background apps": 51668932500 (f8c5c3da), the first part without the gestures.
- Last red: 51676205536 (1478191d), only its step "Phone". **Running when this was written: 51729541204 (9c49c75a)**; its parts and plug-ins were green, and
  "Motion" 51729541168, which films the changed gestures, had not begun.

## Next three steps
1. Read the step "Phone" of 51729541204 and "Motion" 51729541168; mend; all lines `ok`.
2. Put the numbers into `docs/BACKGROUND.md`, merge to main.
3. A second review of the merged whole (asked for, not done), then the test plan on the phone, steps 1 to 6: they need no sleep.
