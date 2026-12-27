# What to bring to KiteOS on laptops, in order

Put together on 25 December 2026 from the files beside this one, for the owner to choose from. Order: what can lose work or lock somebody out first, then
security, then battery, then comfort and tests. **Size:** S up to half a day, M a few days. Each names its file and number; there is what was seen, where the
code is, and how to check it. Nothing here was changed in kite-os unless it says so.

**Since 26 December 2026** the session "Kite OS desktop audit and fixes" carries these lessons out, for KiteOS v2026.12.20; some are in v2026.12.19 already.

**Done:** most of the faults of `apps.md` 8 (moves to a card, half photos, read-only files and the like): KiteOS 2026.12.17 and 2026.12.18.
**Still open there, eight small ones of one to four lines each (the first table of `apps.md` 8); these two come before number 1 below:** "Paste" in Files can move files that
a web page's words name, instead of copying; one song whose name is not UTF-8 ends Music's look through the folders (the second is read from the code, `file_uri` raising is tried).
A test never runs: `tests/shell/test_phone_client.py` defines `test_start_app` twice.

## Do these first
| | What somebody notices | Size | Where |
|---|---|---|---|
| 0 | **The desktop ends, with all that is open, ten seconds after the last X11 program was closed**, when the compositor is busy just then (a fault of wlroots 0.18.2; it ends Debian's Wayfire five times of five in a test) | S, patch ready (`patches/wayfire/41`) | `sanitise.md` 1 |
| 1 | A tab that runs out of memory ends all of Brave, with every tab | S, one property | `background.md` 1 |
| 1a | A dark screen that no key lights: a video (or any full-screen window) that begins while the screen is off; and one that ends at night lights the screen, which then stays on | S, a patch that is there (`patches/wayfire/17`) | `shell.md` 11 |
| 2 | An installation breaks off in the middle when App Centre crashes or is ended | S | `system.md` 1 |
| 3 | An alarm stays silent when the disk is full, when the shell is not well, or in the hour summer time skips | S | `calls.md` 1, 3, 4 |
| 4 | Accessibility, Power and Keyboard on the login screen lie under the on-screen keyboard | S, patch ready | `image.md` 1, `kite-os-patches/0007` |
| 4a | An X11 program that draws only once (a message, a splash screen, a page at rest) can stay invisible until something in it changes, above all the first one after signing in | S, patch ready | `audit-kit.md` 1 |
| 5 | A long copy on battery stops because the computer falls asleep | S | `background.md` 2 |
| 6 | A power cut costs what was typed in Notes and Text Editor; a copy it cut off is never mentioned again | M | `apps.md` 1, 3, 4 |

## Security
| | What | Size | Where |
|---|---|---|---|
| 7 | A .deb can be exchanged between your yes and the installation | S | `system.md` 11 |
| 8 | A network's name can write a line into what the firewall reads, and pass for a trusted network | S | `system.md` 9 |
| 9 | Two changes at once can leave the firewall with the older rules | S | `system.md` 8 |
| 10 | A disk set up for apps may bring programs with root's rights | S | `system.md` 15 |

## Battery
All of these are expected, not measured on a laptop. Measure 11 to 13 together, before and after.
| | What | Size | Where |
|---|---|---|---|
| 11 | The kernel's small work waits and is done together: `rcu_nocbs=all`, `workqueue.power_efficient=1`, and no lockup detector on battery | S | `power.md` 1, 3, 4 |
| 12 | A minimised video keeps the screen on | S | `background.md` 6 |
| 13 | Scroll bars wake a hidden window twice a second; Settings > Sound records the microphone while it is open | S | `mobile-kit.md` 8, `system.md` 2 |
| 14 | `kite-resource-report` shows what wakes the computer, `kite-power sleep` what woke it from sleep | S | `audio.md` 1, `power.md` 2 |
| 15 | Video and Camera hand their pictures over instead of copying them | M | `video.md` 1, 2, `apps.md` 6 |

## Smoother
| | What | Size | Where |
|---|---|---|---|
| 16 | The first picture of the lock screen can be missing until something else moves | S | `motion.md` 5 |
| 16a | Turning a tablet: the movement is upside down, goes through the dark, begins before the windows are ready and jumps into place | S, patch ready | `audit-fluid.md` 1 |
| 16b | Notes scrolls a full page at half the cost | S, two lines | `audit-fluid.md` 2 |
| 17 | A colour asked for in the wrong state restyles a whole window at each drawing | S | `mobile-kit.md` 6 |
| 17a | A laptop left at its login screen on battery never dims or sleeps | S | `signin-sleep.md` |
| 18 | Pages of Settings and Files' Properties stay in the memory after they are closed | S | `system.md` 6, 16 |
| 19 | 0.6 s less until the login with the Firewall installed | S | `image.md` 4 |
| 20 | Task view without a full-size copy of every window | M | `motion.md` 2 |

## Work less, find more
| | What | Size | Where |
|---|---|---|---|
| 21 | Build artifacts are kept for two days instead of 90: 77 GB so far, and the account's storage was full | S, four lines | `image.md` 2 |
| 22 | Pictures of every window in light, dark and large text at each push, measured by a script | M | `mobile-kit.md` 1 |
| 23 | Films of the compositor with a finger and a clock of their own; a random test with the address sanitiser | M | `motion.md` 1 |
| 24 | Wi-Fi, hotspot and flight mode tried with a card made of software | M | `modem.md` 1 |

The rest is worth a look when its file is open anyway. Put aside with a reason: pausing apps on laptops (`background.md` 3: measure Brave first), a start-up image for
one computer only (`image.md` 3: a disk moved to another computer needs a way out).
