# Hand-over: apps in the background (`wip/mobile-background`), 25 December 2026, second agent

What it is: apps off the screen pause after 10 s, check for messages together, end when memory is short; the phone sleeps with its screen
off. Read `docs/BACKGROUND.md` first: model, deadlock table, D-Bus interface `org.kiteos.Life1`, test plan for the phone.
Nothing has run on a phone.

## Done
- First part on main (772cb8af). Second part, together with the gestures, and the second audit: on this branch, merged with main a8e91f1b, ready to be merged.
- **Joint test.** Run 51729541204 failed on two faults of the test itself: the stand-in shell wanted input-method-v2, which the phone's list of plug-ins does not have
  (`puppet.py` now does without), and the lock it left behind made all that followed fail. The memory test filled its machine before it began. Mended.
- **Second audit.** Found and mended, each with a test (`tests/life/test_*.py`, `vm/inside.py`):
  - Brave's processes are in `app-org.chromium.Chromium-PID.scope`, not in ours: neither a second start nor `kite-life wake` let it go on, so the new one would have ended
    the old after 20 s; Electron apps were paused by half. `cgroups.same_app`, `Group` with several parts, `Life.enter`.
  - VTE gives a shell its own scope: a command in Terminal did not count, the terminal paused and the command stood still. `cgroups.terminal_scopes`.
  - A button of a notification from a paused app did nothing. `ThawSender`, called by `kiteshell/notify.py`.
  - A film kept the screen on from behind and when paused, over Wayland and over kite-powerd. `kite-rest/hidden`, `Daemon.feed_holds`. KeepScreenOn kept the phone awake with its screen off.
  - Cut off from the compositor's news the service went on with what it knew, and would have paused the app in front. `Life.listen_to`, `wf.Watch(on_close=)`.
  - Kept the phone awake for ever: a call that is over but not deleted, or whose ModemManager died; a root shell in Terminal; a sound server that hangs; an app called all the time; an order to sleep of which nothing came;
    a page that loads for ever.
  - The clock: check-ins stopped when it was set back by weeks, reminders came up to a day late when it was set ahead, a "night" of fifty years. `device.clock_changes`.
  - Downloads that are slow or stand still were paused; holds from before a crash were not recognised after it; the portal's file chooser was paused as if it were an app; the bus's memory for apps paused for days;
    one app that does not die kept all others from ending; a card was missing when the kernel was quicker.
  - kite-powerd: never given up on, and a watchdog.

## Runs
All on 2a5be8c1 or, for the compositor, the same source: Background apps 51738724994 (204 checks), KiteOS tests 51738728810, Motion 51734422597 (654 checks): green. After that only a
merge of main that changes nothing in kitelife, the compositor or kite-powerd, and documents.

## Open
- A finger along the bottom that let the app beside go on after 104 ms instead of 18: mended on `wip/smooth`, 8 ms now.
- Not covered, with the reason in `BACKGROUND.md`: the primary selection; uploads over HTTP/3; an app that plays silence for ever counts as playing.
- Seen together since 27 December ([services.md](services.md)): NetworkManager, a real ModemManager with a modem in software, a hotspot, X11 programs under the rules. Not the real Brave.

## Worth knowing
- QEMU sleeps to memory properly once per start (then the first wake-up is still noted), and never wakes from s2idle by its clock: hence one machine
  per way to wake up, and S3 instead of the phone's s2idle.
- `virtio-gpu` hangs Wayfire after a sleep; the standard VGA does not.
- A unix socket takes 278 unread messages, whatever their size. PipeWire 1.4 plays on beside a frozen stream.
- Ubuntu's Debian keys are too old for trixie: the test's system comes from Debian's container image.
- An app that opens behind another never "leaves" the screen: it needs its own start of the ten seconds (fixed, unit test).
- `/tmp` in the machine is memory: what a test leaves there is missing in the memory test.
- Pictures of the test phone: artifact "pictures" of "Background apps".

## Next
1. Merge to main.
2. What the second audit changed was read by somebody else on 27 December 2026: one fault, in `Life.listen_to`, mended ([passwords-audit.md](passwords-audit.md)).
3. The test plan on the phone, steps 1 to 6: they need no sleep. The real Brave first: a link from Messages with Brave paused.
