# Hand-over: the browser (branch `wip/mobile-browser`, 25 December 2026)

Read `docs/BROWSER.md` first (what it is, why WebKit, memory, security, tests), then `docs/desktop-lessons/browser.md`.
Nothing of it has run on the phone. main was merged in at b05db1f0.

## Done and seen green (Browser run 51676361175, 7193c9b0)
`kite-browser` 0.1.0: interface, Shields, tabs paused and let go, sandbox, a process for each site, downloads, web apps, reader, private tabs, keyboard; 33 screens without a finding.

## Half done: pushed in 32115d18, **no result yet when this was written**
| What | Files |
|---|---|
| The image carries kite-browser instead of Brave. Brave's key and repository stay in the image, and the build tries a (simulated) installation | `kiteos/build.sh`, `kiteos/src/scripts/build-browser.sh` (installs its tools; Rust 1.101 pinned), `image/build-rootfs.sh`, `image/check-rootfs.sh`, cache keys in `image.yml` |
| Default browser | `kite-browser/etc/xdg/kiteos-mimeapps.list`, `DEBIAN/postinst`, `prerm`, first favourite in `kiteshell/start.py` |
| A page opened in QEMU, its tab in a sandbox | `tests/vm/phonevm.py` |
| Web apps follow the browser's background setting | `kitelife/policy.py`, `phonesettings/appinfo.py`, `tests/life/test_rules.py` |
| **Battery:** a browser left for another app was woken 58 times a second (the kit's gallery: once in 30 s). Suspected: the spinner of the hidden "getting ready" screen. It is now destroyed; **not proven to be the cause** | `ui.py` `_stage`; `tests/browser/app_test.py` now fails above 60 in 30 s and prints the main loop's sources |
| Load time by the page's own clock (`page_ms`), kite and brave three times each; never run | `tools/browser-bench/bench.py`, `browser-bench.yml` |

## Numbers beside Brave's (MB, median of three, all drawn in software, GitHub's arm64)
| | 1 tab | 5 | 10 | after 5 min | processor in the background, ms a minute | woken a second |
|---|---|---|---|---|---|---|
| Brave | 586 | 859 | 1146 | 1046 | 458 | 19-23 |
| Brave, all but 3 tabs discarded | 585 | 734 | 754 | 699 | 100 | 10-14 |
| kite-browser (3 of 10 loaded) | 408 | 606 | 608 | 607 | 332 | 49 |

Runs 51655570589 (Brave) and 51665232512 (kite-browser, before the battery change).
- **Not as good as Brave:** a loaded tab costs more (about 105 MB against 63); a tab let go loads again; more wake-ups, and more processor time than Brave with discarded tabs.
- **Load time is open:** 1299 ms against 373, but ours includes starting a Python program for each address and was taken before the hiding rules were made faster. Cold start 1.5 s for both.
- **What the owner loses without Brave:** Netflix, Disney+, Spotify (Widevine); video calls (no WebRTC in Debian's WebKitGTK); extensions; sync; saved passwords; frames of other sites kept in their own process; some adverts in YouTube videos; sites made for Chromium only.

## Open faults
- "Phone screens" 51676361201, part 2: "the window did not make room for the keyboard (740 high)", the kit's gallery, screen `keyboard`. Not the browser's; also seen in 51665232396. Pictures not looked at.
- "KiteOS tests" 51730077317 (32115d18) red: five `kite-update` tests. main at b05db1f0 was red too; 61a463d8 on main is about these tests. Not compared line by line; merge main.
- The kit: a page with `top`, pushed, whose content fits, lays its cards under the title. Worked around in `pages.Tabs._down` (`queue_resize`).
- `application/pdf` and the like go to KiteOS's own apps; whether every handler exists on the phone was not checked.

## Found out, not written elsewhere
- `kiteos/build.sh apps` needs the folder of `native` beside it (`<folder>-native/browser`) or `KITE_BROWSER_PARTS`. Both build scripts of the browser come before `build-packages.sh`.
- The ad-blocking lists are those of the day the apps were built; the workflow's cache keeps them until a source file changes.
- Adding `kiteos/src/browser/**` to the cache key of what is compiled means that a change there builds the compositor again.
- If the simulated installation of Brave fails, look first at the image's package sources: it is the first time the build asks them.
- The phone's kernel config has what the sandbox needs (`USER_NS`, `PID_NS`, `SECCOMP_FILTER`); only read, not tried.
- A second start hands over by D-Bus, which should let a paused browser go on (`docs/BACKGROUND.md`); not tried with this browser.

## Runs
Last green: Browser 51676361175. Last red: KiteOS tests 51730077317. Not finished: Browser 51730077262, Image 51730087753, Phone screens 51730077281, Background apps 51730077257, Motion 51730077263.

## Next three steps
1. Read Browser 51730077262. If the wake-up check is red, its `SOURCE` and `CLOCK` lines say what still ticks. Then Image 51730087753: look at `06-browser`, and put the image's new size into `docs/IMAGE.md`.
2. `gh workflow run browser-bench.yml --ref wip/mobile-browser`; put memory, processor time, wake-ups and `page_ms` into `docs/BROWSER.md`, worse ones included. Merge main.
3. The owner decides whether Brave leaves the image (the list above). Then an audit by somebody else (`docs/AUDITS.md`), and `tools/browser-bench/phone.py` on the phone: what a tab costs with the real graphics chip decides whether the memory numbers hold.
