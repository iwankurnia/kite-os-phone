# Hand-over: what makes the phone better (branch `wip/enhance`, 27 December 2026)

The list and its reasons: [../ENHANCE.md](../ENHANCE.md). Built from it: words and emoji on the keyboard ([../MOBILE-KIT.md](../MOBILE-KIT.md), "Words"), Calendar ([../CALENDAR.md](../CALENDAR.md)),
Weather ([../WEATHER.md](../WEATHER.md)). **Nothing has run on the phone.**

## Where others are touched
| What | Whose | Why |
|---|---|---|
| `patches/wayfire/26-only-before-the-cursor.patch`, kite-wayfire +kite7 | the compositor, `smooth` | taking a word back took letters behind the cursor, too. `smooth` has a patch 25 and the same new number +kite7: both belong into that one build |
| `scripts/build-compositor.sh` (with `KITE_FILM=1` also `libinput-method-v1.so`), `tools/local plugins` | `smooth` | the tests run Debian's Wayfire, which lacks patch 26; the line in `tools/local` is `smooth`'s own, word for word |
| `phoneshell/glance.py` | the shell | a line for each hour ahead; asks for new weather when somebody looks |
| `kiteclock/phone.py` | `calls-rest` | its wheels moved to `kitemobile/wheel.py`, nothing else |
| `kitebrowser/ime.py`, `engine.py` | the browser | a private tab tells the keyboard to learn nothing |
| `tests/mobile/inside.py` | the tests | step `press WORDS` presses the keyboard's own keys, variant `keys-light` |

## Found on the way
- Wayfire's bridge between keyboards and text fields (above): with Qt 6 a corrected word stood there twice, seen in `typing_toolkits.py` before the patch, right after it.
- GTK 3 has no hint for private fields, so the browser says it over the bus (`org.kiteos.Keyboard.Private`).
- Leipzig's word lists (CC BY, with pairs of words) could not be reached from here on 27 December. They would give better guesses for the next word than the 90 lines by hand in `scripts/words/next.txt`.

## Decided
- Indonesian and English are on by themselves for somebody in Indonesia whose phone speaks one of them; for another language nothing is offered, because its words would be taken for slips.
- BMKG or Open-Meteo, GPS or a name, a cloud calendar or files: in ENHANCE.md, WEATHER.md, CALENDAR.md.

## Runs
| | What | Result |
|---|---|---|
| Laptop, after the last merge of main (with `smooth`'s patch 25 beside 26) | plug-ins built, unit tests, typing, pictures of all that is new, `--together` | 411 passed, 1 skipped; 66 checks and 41 screens without a finding; together green (before `media-rest` came in) |
| Laptop | typing in GTK 3, GTK 4, Qt 6, X11, Terminal, the kit, with patch 26 | 66 checks, 0 failed; before the patch Qt 6 failed three |
| Laptop | pictures: all of Calendar, Weather, the keyboard, Settings > Keyboard, two of Clock, Home; light, dark, 160 % | 0 findings, each looked at |
| Laptop | done by touch: 16 things in Calendar and Weather, then the file | ok |
| Laptop | touch (152 checks), together, lock, measurements | green |
| Laptop | not run: `soak`, `chip`, the rest of `does`, the whole `round` in one go (the laptop's places were taken for up to twenty minutes at a time) | the first three are in GitHub's run of all screens |
| GitHub | Motion 52039608051: kite-wayfire with patch 26 built, all films | success |
| GitHub | Shell screens 52041236163 | success |
| GitHub | Phone screens 52041233499 | one finding: `weather-old` had got the real weather from the internet; the tests have a server of their own since, 0 findings on the laptop. All else green |
| Laptop and GitHub, after the very last merge | browser engine and fields (laptop), unit tests, Phone screens 52059253503 | green; Browser 52059249609 was still running |
| GitHub | KiteOS tests 52043795871 (one test was red before: Weather opened the browser inside its own scope; mended), Browser 52043791922 | success |
| GitHub | Image 52041238606, all of it | Calendar and Weather open in the real system. One check red: Settings had not shown its window after 45 s in the emulator, cause not seen; again with the last code (52056158692, `otherwise_done`): every app opens, all green. In between 52054537192 stopped at "busybox has no poweroff": `grep -q` in a pipe with pipefail, mended in `image/build-initramfs.sh` |

## Only the phone can tell
1. Whether a real thumb is served as well as the made-up one: write twenty sentences in each language, count what is put right wrongly. The numbers to turn are `near` and the prices at the head of `wordlist.py`.
2. Whether the words come within a blink after a letter on the small cores (`KITE_KEYBOARD_LOG=1` prints what drawing costs).
3. A reminder with the phone asleep: on the minute, with its sound, asleep again after it.
4. The line on Home after a night: old weather goes, new comes some seconds after the screen is on, also over mobile data.

## Every September
The ministers' decree for the next year: `share/kite/mobile/holidays/ID.json`, "days", "leave", "until". `test_calendar.py` counts them.
