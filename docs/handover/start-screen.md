# Hand-over: the start screen (branch `wip/start-screen`, 26 December 2026)

Read "The start screen" in `docs/IMAGE.md` first: who draws it when, the words, the tests. The owner's wish and choice: `image/start/README.md`.

## State
RESULTS

## Worth knowing
- **A quiet console and the damage worker.** `fb0/state = 1` keeps fbcon off the picture. Linux after 6.12 sends nothing to the panel then either
  (`drm_fb_helper_damage_work()`): the ring would stand still on the phone. Patch 0509 looks at `suspend_state` instead; without it the picture is
  there and does not move. Debian's 6.12 in the image test does not have that look, so only the phone shows whether 0509 does what it should.
- **The first mode set.** Until somebody asks, decon scans out S-Boot's buffer with uniLoader's picture. `kite-splash --start` writes the picture into the new
  framebuffer, waits 60 ms for the driver's worker to copy it, and only then asks (`FBIOPUT_VSCREENINFO` with `FB_ACTIVATE_FORCE`).
- **`end` in `/run/kite/start`** is for one that has been started and not yet drawn when a fault page comes: `killall` alone could miss it.
- `over` is written by kite-splash once a compositor has kept the screen for three seconds: later ones count "too long" from their own beginning.
- The kernel's messages are no longer on the screen after a failed start; they are in `/var/lib/kite/boot/logs` as before, and on the image for tests.

## Only the phone can tell
- That the panel shows uniLoader's picture without a flicker, and nothing of the change from uniLoader's buffer to the driver's.
- How long uniLoader needs for it with its caches off (estimated: a tenth of a second or two), how smoothly the ring turns.
- That the words "Switching off…" stay until the screen goes dark.
