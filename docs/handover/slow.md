# Hand-over: windows that did not come (27 December 2026)

Two faults of the image's test in QEMU that nobody had explained, and main's full tests of 27 December, 12:55.

## 1. An app does not show its window: two faults in KiteOS, both mended
**Seen:** 90 s without the app in front, Home on the screen, no exception: Settings in runs 52006470530, 52041238606, 52065276523 (main) and
52077493535 (this branch, with the first mend), Screenshot in 52054132264. All on GitHub's slower machines (33 to 38 s to KiteOS's start, the others 19 s).

**I first took both for one.** The mend of (b) was proven and Settings failed again. What the test keeps since then showed it: Settings *had* a window, opened
eight apps before by Drivers, which is a page of Settings; it is the only app of the list that is open already when its turn comes.

**(a) An open app that did not come to the front: Settings, all four times.** A program that is started a second time asks for its window; GTK's request needs a token from a
touch and is refused without one, so `kitemobile/window.py` asks KiteOS's compositor itself: once, waiting two seconds. A compositor with no time for
that (the journal has "compositor did not answer: timed out" at nearly each app) meant that nothing happened, and nobody was told.
**Mended:** it is asked again for twelve seconds, and the app is not paused meanwhile. The proof on the laptop (`--starts 18 again`, the compositor stopped for five
seconds just then): 6 of 6 lost before, 6 of 6 there now, 0.2 s after the compositor goes on. On the phone a tap on an icon of an open app goes
another way (the shell orders the task); this one is for notifications, services and `kite-settings PAGE`.
What is not known: the image kept no word of the lost request itself. The same step also gave up when the app had not heard yet that it was no longer in front; that
is mended, too (a window that was open before is always asked for).

**(b) An app whose process was paused in the middle of opening it: Screenshot.** KiteOS's small apps (Settings, Files, Calculator, Clock, Screenshot, Text Editor...) share one process,
`kite-apphost`. kitelife pauses a process whose last window has been off the screen for ten seconds, and lets a paused one go on for ten seconds when it is called over D-Bus. Neither
asked whether it was in the middle of opening a window. So: Home, then another of these apps about ten seconds later, or one that needs longer
than ten seconds: the call had already been taken, the process was stopped halfway, and nothing was left that could wake it.
In 52054132264 the next app's call let the process go on: the picture that should show Settings shows Screenshot.

**On the phone** (b) can happen on any start of such an app that meets the ten seconds, or that takes long because memory is short.
A second tap on the icon would have woken it.

**(b) mended** (`kitelife/service.py`, `kite-apphost`; rule in `BACKGROUND.md`, "One that was asked for something is let finish"):
- the app host says when it begins to work on a window and when it is done (`org.kiteos.Life1.SetOpening`), a minute at most;
- a second passes between listening for calls and pausing; a call, a window or a second start of the same app in it puts the pause off;
- any other app that was called or started again within a minute and is at work in that second gets another ten seconds.

**Cost:** two small D-Bus messages for each app that is opened, one second more before each pause. No timer or process that stays. Nothing on laptops.

**Tests:** `test_opens_slowly` (Background apps, real scopes and freezer) and four in `tests/life/test_service.py`; `only=opens` of the Image workflow: Settings
asked for at sixteen moments around the pause, in the real image. **On the laptop, in a minute:** `tools/local run OUT --starts`, the real compositor, app host, Settings
and kitelife, three phones side by side; part of `tools/local round`. With `SLOWER=60`, all of it on 60 % of one processor: 5 of 16 took 31 to 38 s without the mend.

## 2. "The new PIN signs in" gave up waiting for Home: the test, mended
Run 52039633727. Its picture `13-open-again` shows "Choose a new PIN" with "One moment..." where the good runs show the pad. The test waited for `open=yes`,
which kite-crypt says as soon as the recovery key has opened the home; the new PIN is written after that, and only then does the pad come back. On that
slow machine the test typed the PIN before, into nothing. It now waits for the page.

## 3. Main's full tests, started 12:55 (commit 73ce4648)
Fifteen of the seventeen workflows were green. Red:
- **Background apps** 52065276464: `kite-splash-draw`, "and asks that one, too". The test took the framebuffer away for 60 ms; a drawing that is slow just
  then looks up to 400 ms apart and never saw it. The test, mended: it waits until the program has seen it.
- **Image** 52065276523, two checks:
  - Settings did not come: 1 (a) above, on a slow machine (34 s to KiteOS's start).
  - "How often to look for messages": **a fault in KiteOS, mended.** "Often" was chosen at the first start and "Normally" is what the phone did. The shell
    told kitelife once as it started and noted that all was done; when kitelife starts after the shell, nobody hears it and the choice is lost for good. It is
    now owed until kitelife has taken it (`phoneshell/firstrun.py`, a unit test; the run kept no journal of that moment, so that this is what happened there
    is concluded from the code and the "normal" it found).

Seen in my own full run of Background apps (52069492120): the test in which the kernel ends one page of an app gave the app its memory limit while it
was still starting, and the kernel took the app as well. The test, mended: it waits until the app's memory stands still.

Phone screens 52077509650 (my branch): "one flick in one jump throws it". The compositor took 240 ms for each touch on that machine, so the finger rested
before it was lifted, and a finger at rest throws nothing. The test, mended: such a flick is not counted.

## What the image's test keeps from now on
- When an app shows no window: which processes are stopped, where in the kernel each one waits, `kite-life status`, the compositor's state, the app host's Python
  stacks, the last four minutes of the journal ("... did not come" in the report).
- "How long each app took to its window", with the time of a fixed piece of work beside it, which says how fast the machine was.

## Runs
| What | Without the mend (`wip/slow-red`, deleted) | With it |
|---|---|---|
| Background apps, `test_opens_slowly` | 52068085351: a window that takes 14 s never comes (45 s waited), also asked for 8.0 and 9.7 s after leaving | 52068088827: all come, after 14.1 and 6.1 s, which is what they need |
| Laptop, `tools/local run OUT --starts`, 16 times, a minute (stand-ins for scopes and freezer, paused after 0.6 s) | three of 16 fail: asked for 0.3 and 0.4 s after Home never (45 s), 0.6 s after 30.6 s (`--starts 16 without`) | all 16 after 0.2 to 0.4 s |
| Image, `only=opens`, 16 times | 52066224813: five of the 16 asked for 10.0 to 10.9 s after Home take 44 to 50 s | 52066228512: 7 to 15 s each |
| Laptop, `--starts 18 again`: Settings has a window, the compositor stands still for 5 s each third time | 6 of 6 of those lost | all 18 there |
| Image, `only=otherwise_done` (every app, the first start's choices), 5.1 s for the fixed piece of work: one of the slow machines | 52077493535: Settings not after 91 s | 52090964745: all 24 apps, Settings after 12.5 s; "Often" is kept |

After the merge of main (audit): Background apps 52086453872, KiteOS tests 52086463773, Shell and motion 52086467040; with the last change Phone screens 52091018855, Shell
screens 52091022221: green. The whole Image workflow ran on 52077493535 (before the last mend: only Settings red).

In the image the app came after all: the program that starts it gives up after 30 s and asks once more, which lets the process go on. On a slower
machine it is paused again before it is done.

## Only the phone can tell
Whether a minute is enough for Settings' first window with memory short, and how long the apps really take.
