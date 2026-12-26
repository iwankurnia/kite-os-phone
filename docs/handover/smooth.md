# Hand-over: even movements, the lock of a busy phone (`wip/smooth`), 27 December 2026

The points of `docs/OPEN.md` for this track. **Proven in containers on a laptop and on GitHub's machines, nothing of it on the phone.**

## What was found and mended
| Point | What it was | What it is now | Test, seen failing before |
|---|---|---|---|
| The first swipe after a start | the graphics driver makes the chip's code for a drawing program at its first use, for each way it is used | `kite-motion-rehearsal.hpp` uses each once, unseen, under the sign-in's picture; also the first words (fonts, icons). MOTION.md, "The first movement" | `--first`; `life=phone`: the app beside goes on after 41 ms in the very first movement, 494 on main |
| Mesa's kept code | | kept over a restart, in the right place, for the sign-in's compositor too (greetd's home): the second start needs 0.5 s of it in place of 1.9 with software drawing. Panfrost does the same (read) | `--first` starts twice |
| Home's pages | a third of the screen painted by GTK and sent in each frame | `strips.Slides`: the pages' pictures lie under Home's window, a step is a message. 9.2 screens sent for a page before, 1.4 to 1.9 now. The pictures are made while the finger has not moved yet. The step at a page's end is gone | `LIMITS` of `home-page`, `test_strips.py` |
| A letter in Start's search | all results laid out and the whole screen painted, two to three times a letter | rows, cells and cards that are found again stay; the web's row is there from the first picture; boxes without a ground are not repainted when their height changes; the page keeps its height while somebody types; the veil at the foot without a mask over all of it | NUMBERS |
| First visit to a tab | its page was made by the tap | `set_tabs(ahead=True)` in Clock, Music, Phone: the pages beside the one in front, while the app is in front and nobody does anything | `behave.py`, `tabs` |
| An app that comes by itself | grew from 90 % in the middle | rises from the foot as Start does, as wide as the screen, the app before darker behind it | film scene `arrives` |
| Search field with reduced motion | away for two frames | stands above the keyboard at once, from the picture there is | scene `start_typing_calm` |
| The app beside goes on late | it was called at the finger's second word (12 px), and that waited behind the first frame of the movement | called as the finger is recognised (6 px, and clearly sideways), before anything is painted: 8 ms, 17 to 104 before. On the way Home nobody is woken, as before | `motion-gesture.cpp`; `life=phone` |
| Wayfire's IPC | wrote without waiting; the rest of a message was dropped | `patches/wayfire/25`, kite-wayfire +kite7: 4 MB may wait for a client, then it is cut off; 32 may wait at the door in place of 3 | scene `slow_listener`, `--deaf` |
| `kite-power-key/screen-on` | was there already since 26 December, and the calls service uses it | documents corrected | `test_service.py`, `power.py` |
| **kite-lock on a busy compositor** | **the lock screen's program ended by a fault, or hung, before it had locked: nothing tried again, and the phone stayed open.** And "covered" was said two seconds after "locked", drawn or not | tried again five times within eight seconds, a hanging one after 30 s; a compositor that does not answer is waited for (`covered.Patience`, 20 s at most); `kite-lock` waits 90 s for its answer in place of 20 | `--lock-busy`, `test_recovery.py`, `test_lock_covered.py` |
| Lock screen's page in the hand | the whole screen painted and sent in each frame | only the bands with words on them; between the two pages the blurred ground is a ready picture, made while the finger has not moved, gone after four seconds | NUMBERS |
| The turn's direction | no test | two bands on a window, followed through each turn by their angle | `--turns`; `--turns wrong` fails |
| `plymouth-start.service` | failed once | plymouth is masked on phones, the start screen is uniLoader's and kite-splash's; both are looked at in `check-rootfs.sh` and `phonevm.py` | |

`tools/local plugins` had stopped making the films' camera: `--film`, `--fluid` and `--power` ran with an old one, or not at all. It makes it again, and Wayfire's `idle` and `ipc` with our patches.

