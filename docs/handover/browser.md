# Hand-over: the browser (branch `wip/mobile-browser`, 25 December 2026)

Read `docs/BROWSER.md` first (what it is, why WebKit, memory, security, numbers, tests), then `docs/desktop-lessons/browser.md`.
Nothing of it has run on the phone.

## Where it stands
| Goal | State |
|---|---|
| Battery in the background | reached: **0.5 wake-ups a second** with ten tabs open (Brave 20), 6 ms of processor time a minute (Brave 286); with four tabs 13 in 60 s. It was 58 a second. Browser 51769149229, measurements 51769149391 |
| Image with kite-browser as the default and Brave beside it | builds; a page opens in kite-browser, seen in the picture, its tab in a sandbox (Image **51776110724, green**, with the gestures and everything on main at efd7919b; before that 51771379069) |
| Numbers again | done, 51769149391, all in `BROWSER.md`: 596 MB against 1152 with ten tabs; slower than Brave with films and with pages of many elements |
| Audit of security by somebody new | done, `BROWSER.md`, Audits, round 3; each finding with a test where the engine can be asked |

## What ticked
1. The spinner of the hidden "Getting the Shields ready" screen: 60 a second, in our own process. The predecessor's change (the screen is destroyed) mended it: Browser 51730077262 counted 603 wake-ups in 30 s ...
2. ... of which 600 were the test's own: `tests/mobile/probe.py` asks every 50 ms whether the app is busy, in every app it looks at (the gallery beside it: 600). `app_test.py` now switches that off.
3. The page in front went on drawing and running its scripts after one had left the browser: Wayland does not tell a program that it is out of sight. Now it stands still 4 s after the browser has lost the focus.
4. What is left: WebKit's own look at the free memory, every 5 s, and one of its receiving threads.

**Do not trust the older wake-up numbers** (49, 19-23, 10-14 a second): they were differences of two sums over threads, and a thread that ends takes its count with it (one run came out at -7 a second). `bench.py` now
follows each thread.

## The switch for Brave
`brave-browser` in `image/packages.list`, one line. With it both are in the image, without it kite-browser alone (about 480 MB less). Links open in kite-browser either way; `check-rootfs.sh` looks at that, and the build
asks apt whether App Centre could install Brave either way.

## Open
- **The compositor's graphics memory, found last, not solved** (`GPU=1 tools/local browser OUT textures`, the laptop's Intel chip, 62 frames in 14 s): with the page drawn in memory (`KITE_BROWSER_SOFTWARE=1`)
  the compositor went from 18 to 1218 MB while one page loaded, about 20 MB for each frame that names the whole page as new, and kept it while nothing moved; in one run it was killed for it. With WebKit's own drawing by the chip, which
  is the phone's normal way, it stayed at 98 MB, and 72 to 77 MB in the browser's processes. A page that changes five times a second grew it by about 20 MB a frame for 14 s without a pause (18 to 1438 MB), so it is no short-lived store of the driver's.
  The kit's own rows, drawn in memory like all our apps, went from 58 to 118 MB with one tap and stayed there when closed: **other apps may be hit too**. Not known: whether Panfrost and kite-wayfire do the same (this was the
  Wayfire of the test container), and whether it is ever given back. None of this is in the memory numbers of `BROWSER.md`, which count processes, all drawn in software. Next: count it on the phone, and see who keeps the textures (wlroots or the driver).
- `tools/local browser OUT`: `engine` and `fields` are good on the laptop; **`screens` is not**: the container's 1.5 GB run out, for the reason above (the 35 screens were last green on GitHub, Browser 51769149229). Until then
  `gh workflow run browser.yml --ref BRANCH` for the screens.
- Red on main too, not ours: "Phone screens" part 2 (Task Manager's chip 'Memory' takes 87 x 48), parts of "charging" and "volume up" in the image's test (main's own run 51742314412).
- Slower than Brave: a page with a film (1614 ms against 410 the first time, 562 against 365 later) and one of many elements made by a script (917 against 725). The film's reason is not found; GStreamer's list of plug-ins made beforehand did not help. The way there is `tests/browser/probe`.
- A web app may go on in the background when its site may send notifications **and** Settings > Apps lets the browser wake or run. That chain (KiteOS thaws the browser, the page fetches, a notification comes) is not tested together.
- `application/pdf` and the like go to KiteOS's own apps; whether every handler exists on the phone was not checked.
- The kit: a page with `top`, pushed, whose content fits, lays its cards under the title. Worked around in `pages.Tabs._down` (`queue_resize`).

## Found out, not written elsewhere
- `kiteos/build.sh apps` needs the folder of `native` beside it (`<folder>-native/browser`) or `KITE_BROWSER_PARTS`. Both build scripts of the browser come before `build-packages.sh`.
- The ad-blocking lists are those of the day the apps were built; the workflow's cache keeps them until a source file changes. A change in `kiteos/src/browser/**` builds the compositor again (cache key).
- The phone's kernel config has what the sandbox needs (`USER_NS`, `PID_NS`, `SECCOMP_FILTER`); only read, not tried.
- A link from another app is handed over by a small messenger (`usr/bin/kite-browser`, IS_LAUNCHER): 113 ms in CI in place of starting GTK and WebKit first. It lets a browser that KiteOS has paused go on through the bus (`BACKGROUND.md`); not tried with this browser.
- WebKit writes `user.xdg.origin.url` onto a download from its network process, perhaps after it has said "finished": `downloads.py` clears it at once and 1.5 s later.

## Next steps
0. The branch can be merged.
1. The owner decides about Brave (what he loses without it: Netflix, Disney+, Spotify; video calls; extensions; sync; saved passwords; frames of other sites in their own process; adverts inside YouTube's videos; sites made for Chromium only).
2. On the phone: `python3 tools/browser-bench/phone.py`. What a tab costs with the real graphics chip decides whether the memory numbers hold.
3. A second look by somebody else at what audit round 3 changed (`docs/AUDITS.md`).
