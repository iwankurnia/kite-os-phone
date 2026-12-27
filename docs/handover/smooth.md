# Hand-over: even movements, the lock of a busy phone (`wip/smooth`), 27 December 2026

The points of `docs/OPEN.md` for this track. **Proven in containers on a laptop and on GitHub's machines, nothing of it on the phone.**

## What was found and mended
| Point | What it was | What it is now | Test, seen failing before |
|---|---|---|---|
| The first swipe after a start | the graphics driver makes the chip's code for a drawing program at its first use, for each way it is used | `kite-motion-rehearsal.hpp` uses each once, unseen, under the sign-in's picture; also the first words (fonts, icons). MOTION.md, "The first movement" | `--first`: every first movement is as quick as the second (0.2 ms of the compositor's a frame; 72 for Back and 190 for the first app while two of the uses were missing). `life=phone`, which has no sign-in picture and so only half of it: 232 ms until the app beside goes on, 494 to 526 before |
| Mesa's kept code | | kept over a restart, in the right place, for the sign-in's compositor too (greetd's home): the second start needs 0.5 s of it in place of 1.9 with software drawing. Panfrost does the same (read) | `--first` starts twice |
| Home's pages | a third of the screen painted by GTK and sent in each frame | `strips.Slides`: the pages' pictures lie under Home's window, a step is a message. 9.2 screens sent for a page before, 1.4 to 1.9 now. The pictures are made while the finger has not moved yet. The step at a page's end is gone | `LIMITS` of `home-page`, `test_strips.py` |
| A letter in Start's search | all results laid out and the whole screen painted, two to three times a letter | rows, cells and cards that are found again stay; the web's row is there from the first picture; boxes without a ground are not repainted when their height changes; the page keeps its height while somebody types; the veil at the foot without a mask over all of it | four letters: 10 to 14 screens sent before, 7.6 now, 1.9 of them the keyboard's own; 320 ms of the shell before, 255 now. One picture a letter in place of two or three: GTK's own drop under the cursor, shown and hidden each time, had the whole window painted twice | `does.py`, "no gap" (a fault of this very change: an app that went left a hole) |
| First visit to a tab | its page was made by the tap | `set_tabs(ahead=True)` in Clock, Music, Phone: the pages beside the one in front, while the app is in front and nobody does anything | `behave.py`, `tabs` |
| An app that comes by itself | grew from 90 % in the middle | rises from the foot as Start does, as wide as the screen, the app before darker behind it | film scene `arrives` |
| Search field with reduced motion | away for two frames | stands above the keyboard at once, from the picture there is | scene `start_typing_calm` |
| The app beside goes on late | it was called at the finger's second word (12 px), and that waited behind the first frame of the movement | called as the finger is recognised (6 px, and clearly sideways), before anything is painted: 8 ms, 17 to 104 before. On the way Home nobody is woken, as before | `motion-gesture.cpp`; `life=phone` |
| Wayfire's IPC | wrote without waiting; the rest of a message was dropped | `patches/wayfire/25`, kite-wayfire +kite7: 4 MB may wait for a client, then it is cut off; 32 may wait at the door in place of 3 | scene `slow_listener`, `--deaf` |
| `kite-power-key/screen-on` | was there already since 26 December, and the calls service uses it | documents corrected | `test_service.py`, `power.py` |
| **kite-lock on a busy compositor** | **the lock screen's program ended by a fault, or hung, before it had locked: nothing tried again, and the phone stayed open.** And "covered" was said two seconds after "locked", drawn or not | tried again five times within eight seconds, a hanging one after 30 s; a compositor that does not answer is waited for (`covered.Patience`, 20 s at most); `kite-lock` waits 90 s for its answer in place of 20 | `--lock-busy`, `test_recovery.py`, `test_lock_covered.py` |
| Lock screen's page in the hand | the whole screen painted and sent in each frame | only the bands with words on them; between the two pages the blurred ground is a ready picture, made while the finger has not moved, gone after four seconds | with the clock alone 5.7 ms a frame before, 2.5 now, and a third of the screen; **with three notifications 6.3 before and 6.6 now: no gain**, they fill the page | films of `lock` |
| The turn's direction | no test | two bands on a window, followed through each turn by their angle | `--turns`; `--turns wrong` fails |
| `plymouth-start.service` | failed once | plymouth is masked on phones, the start screen is uniLoader's and kite-splash's; both are looked at in `check-rootfs.sh` and `phonevm.py` | |

`tools/local plugins` had stopped making the films' camera: `--film`, `--fluid` and `--power` ran with an old one, or not at all. It makes it again, and Wayfire's `idle` and `ipc` with our patches.

## Decisions
- **What comes by itself rises from the foot** (it could have come from the right, as the next app along the bottom): it is the way Start and sheets come, it reads the same over Home, over an app and over Task view, and a call
  on both large systems of today covers the screen from an edge, too. Written in PHONE-UX.md, "Motion".
- **A listener is cut off at 4 MB**, not at a time: a phone that was asleep has slow listeners by nature. Ours open a new connection and ask for the state anew (`wf.Watch`).
- **Tabs ahead only where asked** (`ahead=True`): a page may begin something by being made. Costs one timer of 1.2 s after a tab was opened, then nothing; no memory that a visit would not take.
- **The lock screen's page is not handed to the compositor.** That would need subsurfaces on a lock surface, which Wayfire does not draw: a patch in the very code that keeps the phone shut, for a movement of half a second.

## Left, and why
- With notifications on it the lock screen's page costs GTK 6.6 ms a frame here: perhaps 20 to 25 on the phone. If it stutters: `RISE` smaller, or the notifications as one picture that fades only.
- A letter in Start's search still paints what changed, and with the second letter that is most of the page.
- Notes' scrolling is `wip/media-rest`'s.

## Runs
Laptop: unit 289, `--first`, `--turns` (and `wrong`: 7 failed, as it must), `--deaf`, `--lock-busy` in full (stopped at 32 moments, for 1.2 and 3.5 s, and from before for up to 24 s: locked each time), `--typing`, `--does`, `--soak`, `--chip`, `--perf`, films of home,
lock and ring, pictures of Home, Start, search and lock: no findings. GitHub, with software drawing: Motion 52039709537 (films, sanitiser, KiteOS's Wayfire, plain), Shell and motion 52039712086 (with the four new tests),
KiteOS tests 52036395458, Shell screens 52036398367, Background apps 52039714889, Phone screens 52038633853: all pictures and 1 of 4 parts red for "a file somebody sent is taken in" (contacts), which main has now and then
too (laptops-21.md); green three times on the laptop.
**Not run:** the Image (QEMU) on this branch: kite-wayfire +kite7 as a package, the sign-in's picture with the rehearsal under it. The main session's image run after the merge shows both.

## Found on the way
- Since the merge of KiteOS 2026.12.21 the shell wrote an exception at each start: `cardslot.CardSlot.unlocked` had the name of a new method of the laptop's `Drives`. Renamed, with a test. (It did no harm beside the log.)
- `lock.log` was begun anew by every further `kite-lock`, and took away what the one that locked had to say. It is added to now, 64 KB at most.

## Only the phone can tell
1. Right after the first sign-in: `kite-wf call kite-mobile/frames` has `rehearsal`: `under_cover` 7, `most_ms` what one step held up. Above 200 ms for one, say so; after a restart all of it should be a third.
2. The first swipe along the bottom, `worst_ms` in the same answer: under 50.
3. Pull the lock screen up slowly with and without notifications.
4. The power button ten times in a row while an app starts: locked each time.

## To be read closely
`patches/wayfire/25`; `kite-lock` (`next_step`, `watch`, `on_limit`); `kite-motion-rehearsal.hpp` (it changes the scene while the first frames are drawn).
