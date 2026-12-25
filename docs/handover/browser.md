# Hand-over: the browser (branch `wip/mobile-browser`, 25 December 2026)

Read `docs/BROWSER.md` first (what it is, why WebKit, memory, security, numbers, tests), then `docs/desktop-lessons/browser.md`.
Nothing of it has run on the phone.

## Where it stands
| Goal | State |
|---|---|
| Battery in the background | reached: **0.5 wake-ups a second** with ten tabs open (Brave 18), 4 ms of processor time a minute (Brave 282); with four tabs 13 in 60 s. It was 58 a second. Browser 51745018838, measurements 51745859693 |
| Image with kite-browser as the default and Brave beside it | builds, the page opens in kite-browser, its tab in a sandbox (Image 51738953104, checks passed, picture was dark as the screen had switched off). **Image 51747076899 (b69812e, the last code) was in the QEMU test when this was written:** read it, look at `06-browser.png`, put the image's size into `IMAGE.md`. "charging" and "volume up" may be red there, on main too |
| Numbers again | done, 51745859693, all in `BROWSER.md`: 597 MB against 1153 with ten tabs; slower than Brave with films and with pages of many elements |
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
- Red on main too, not ours: "Phone screens" part 2 (Task Manager's chip 'Memory' takes 87 x 48), parts of "charging" and "volume up" in the image's test (main's own run 51742314412).
- Slower than Brave: a page with a film (1455 ms against 439 the first time, 620 against 365 later) and one of many elements made by a script (936 against 726). Not looked into: the film, probably GStreamer looking through its plug-ins anew in each sandbox; the way there is `tests/browser/probe`.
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
0. Image 51747076899, see above. Then the branch can be merged: Browser, KiteOS tests and Browser probe are green on b69812e; what came after it are documents only.
1. The owner decides about Brave (what he loses without it: Netflix, Disney+, Spotify; video calls; extensions; sync; saved passwords; frames of other sites in their own process; adverts inside YouTube's videos; sites made for Chromium only).
2. On the phone: `python3 tools/browser-bench/phone.py`. What a tab costs with the real graphics chip decides whether the memory numbers hold.
3. A second look by somebody else at what audit round 3 changed (`docs/AUDITS.md`).
