# Hand-over: the start screen (branch `wip/start-screen`, 26 December 2026)

Read "The start screen" in `docs/IMAGE.md` first: who draws it when, the words, the tests. The owner's wish and choice: `image/start/README.md`.

## State
Merged into main (6c7f30fa); two mends after that are on the branch: the driver is asked for its mode only once the console is quiet
(asked before, it cleared the screen: black for 0.4 s in the film of run 51891229116), and the test of a forgotten PIN no longer takes the start screen for the pad.

| Run | Shows |
|---|---|
| Kernel 51885551885, Kernel boot 51885555384 | green. uniLoader and the phone's own kernel in QEMU: 76 looks at the framebuffer, nothing but the start screen after the logo |
| Image 51882434270, 51891229116 (stopped after its 65 minutes) | first start, start, switching off: the start screen and nothing in between, but for the black moment above. The fault pages as before |

| | Before | After |
|---|---|---|
| boot image | 19 429 376 bytes | 19 685 376 (uniLoader's picture 31 082, the start-up image's part 149 613) |
| two kernels in one, without start-up images | 25 843 712 | 25 944 064 of 33 554 432 |
| start until greetd, emulated, twice each | 43.4 and 44.4 s (`kite.picture=off`) | 44.2 and 45.3 s |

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
