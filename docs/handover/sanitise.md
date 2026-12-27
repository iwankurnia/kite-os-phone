# sanitise: the whole compositor under a memory checker, and read
27 and 28 December 2026, branch `wip/sanitise` from `wip/audit-final`. The question: why the compositor died twice in the image's test (52092111093, 52137245690; `OPEN.md`).

**No trace of those two deaths, and no convincing cause.** One real fault was found and mended; it can have been neither of the two (below). What was done, what it rules out, and what it does not:

## Found and mended
| What | Where | Seen by | Could it have been the one? |
|---|---|---|---|
| **A sheet of the shell's (a folder, an app's menu, the PIN question) whose program takes its motion object back before the surface goes left a listener on the freed `wlr_surface`**; tidying up afterwards wrote two pointers into memory that somebody else may have by then. Phones only | `kite-motion-phone.hpp` `pre_unmap`: asked is what was seen as the sheet came (`pops->holds`), no longer what its program says of it now | `--moments unsaid` with the checker: dead in each of five sessions before, alive after | **No, as far as the reports say.** It needs a sheet of the shell's that has gone in this order. The kit takes the surface away first; the other order comes with a program that ends (the numbers of its objects are used again, and they go by number). In the first death Settings' own sheet, an ordinary window, was just coming, in the second there was none |

## What there is now
- `tests/mobile/sanitise`: libwayland, wlroots 0.18.2, wf-config, Wayfire with patches 01 to 40 and the phone's plug-ins, all with AddressSanitizer and UndefinedBehaviorSanitizer and `_GLIBCXX_ASSERTIONS` (gcc). The job `sanitiser` of `motion.yml` has it in our plug-ins only, on a Wayfire and a wlroots that
  hide what they read themselves. `tools/local sanitised` (ten minutes, then one), then `SAN=1 tools/local run OUT ...` for any of our tests; `WITHOUT=1` and `KITE_SAN_UNDER="valgrind ..."` for valgrind. GitHub: `sanitise.yml`, by hand.
- `tests/mobile/together/moments.py` (`--moments`): both moments, again and again, by seed: the real shell, keyboard, app host, apps, kitelife's stand-in; App Centre or an app that stands still for ten seconds, Home (or a swipe, Back, Task view) while it loads, the next app 0 to 3 s later by a token as the image's test asks for it,
  killed and stopped apps, the question for a PIN at the first moment of a session with the cover over the screen; the programs or the compositor stopped for up to 88 % of the time, or the compositor for 3 s; programs that ask over IPC and are gone before the answer (`kite-wf` gives up after 3 s); the settings written anew all the while, with plug-ins that go and come.
  With `KITE_TEST_DRM` on a screen of the kernel's (vkms).
- The films (`container.sh`) run on that compositor too, when it is there.
