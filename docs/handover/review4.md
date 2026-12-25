# Hand-over: fourth kernel review, switching off, charging screen

Branch `wip/review4`, stopped on 25 December 2026, 05:17 UTC, before the last builds had finished. main was merged at 0184c05c.
Nothing here has run on a phone. Details: `../SECURITY-REVIEW.md` ("Fourth round"), `../IMAGE.md` ("Charging while switched off"), `../POWER.md` (end).

## Findings
| | What | Fix | Commit |
|---|---|---|---|
| High | Hardware shutdown at 115 C perhaps without effect: bit 31 of `PS_HOLD_CONTROL` never set by us, Samsung sets it at each start | 0508 | a6c95f42, 09a52c04 |
| High | No switching off with a charger in: panic, and KiteOS again | 0507 | a6c95f42 |
| Medium | 5 V for USB devices stay on after a switch-off (the chip runs from the battery) | `s2mu004-typec.c`, shutdown | 0184c05c |
| Medium | A reset waits without limit for blocks that hang | `RESET_LPI_TIMEOUT` in 0507 | 0184c05c |
| Medium | Started at 100 C or more: no hardware shutdown until the next restart | 0508 | a6c95f42 |
| Medium | Failed starts repeated, and fault screens lit, for ever | init: off after 8 starts, or 10 minutes | a6c95f42 |
| Low | Rescue mode ended every `dd`; asking for it counted as a failed start; a button listener could outlive the start-up image | init | a6c95f42, 0d7a66b4 |
| Low | No temperature reading passed as cool; whole `PS_HOLD_CONTROL` written; power key not waited for | 0508, 0507 | a6c95f42 |

Read, nothing found: 0500 to 0506, the three camera sensors, `careful.conf`, make-boot.sh, UCM for calls.
**Unread by a second person:** 0507, 0508 (the main session compared the registers with Samsung's), `uniLoader-start-mode.patch`,
`charging()` in init, the shutdown in `s2mu004-typec.c`. S-Boot itself was not read: no copy was at hand.

## Charging screen
uniLoader looks for `androidboot.mode=charger` in S-Boot's tree and adds `kite.start=` to our command line; init shows it. Written completely.
- Proven on a PC: `tests/test-charging.sh`, all 23 checks (level, dark after 10 s, buttons, unplugging, every doubtful case starts KiteOS).
  Run before 89ed8a8c, which only changed `again` and `switch_off`; the test replaces the latter.
- Proven in CI: `tests/boot`, 21 checks of S-Boot's tree, good and damaged (Kernel run 51729218449).
- **Not proven:** drawing, going dark and switching off in QEMU (`charging()` in `tests/vm/phonevm.py`, never run), shellcheck of init,
  anything on the phone, above all that S-Boot hands over a tree with that word in it.

## The main session's three questions
1. USB cable in: written in `PREPARE-PHONE.md` ("Switching it off", and a row in the table of step 8). With a cable in the phone restarts and
   shows the battery, or starts KiteOS if S-Boot does not say what we expect; cable out first switches it off properly.
2. "Online" without a charger: no. Only the S2MU004's supply counts, and it says no while it feeds the port; batteries of keyboards and
   mice are of type "battery" and skipped; a hotspot has none. For about a second after a USB device is pulled out it may be wrong.
3. Rest of `pmucal_lpm_init[]`: table at the end of `POWER.md`. Only `RESET_LPI_TIMEOUT` mattered (now set). `UP_SCHEDULER` is the first
   suspect if the phone crashes when many cores wake at once. What registers do is read from their names, not from a manual.

## Can 0507 and 0508 be merged by themselves?
Yes. They need each other in no way, nor uniLoader's patch or init. Both compiled at 0d7a66b4; the `RESET_LPI_TIMEOUT` lines came into 0507
later, so wait for a green Kernel run. With 0507 alone, switching off with a cable in ends in KiteOS starting again. The charging
screen needs `CONFIG_FB_DEVICE` (base.config) to go dark. 0184c05c's change in `chips/s2mu004` stands alone, too, not compiled yet.

## Runs
- Green: Kernel 51729218449 and Kernel boot 51729218431, both at 0d7a66b4.
- Red at 0d7a66b4: KiteOS tests 51729218507 (red on main as well, 51728890930) and Phone screens 51729218423 (not looked into).
- Started, result unknown: Kernel 51730160955 and Image 51730191379, both at fadcd0a4, the last code of this branch.

## Next three steps
1. Look at those two runs. Kernel: do 0507 and `s2mu004-typec.c` compile? Image: shellcheck of init, then the "charging" checks and the
   pictures `11-charging.png` and `12-too-warm.png`. If the Image run took an older kernel from the cache, start it again.
2. Have somebody else read what is listed as unread, then merge.
3. On the phone: `grep -o 'kite.start=[a-z]*' /proc/cmdline` and `sudo dmesg | grep -E 'from S-Boot|hardware shutdown'` after switching on and
   after a restart, each with and without a cable.
