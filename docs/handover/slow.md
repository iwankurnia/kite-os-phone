# Hand-over: windows that did not come (27 December 2026)

Two faults of the image's test in QEMU that nobody had explained, and main's full tests of 27 December, 12:55.

## 1. An app does not show its window: a fault in KiteOS, mended
**Seen:** Settings in runs 52006470530 and 52041238606, and once Screenshot (52054132264): 90 s without a window, Home in front, no exception.

**Cause.** KiteOS's small apps (Settings, Files, Calculator, Clock, Screenshot, Text Editor...) share one process, `kite-apphost`. kitelife pauses a
process whose last window has been off the screen for ten seconds, and lets a paused one go on for ten seconds when it is called over D-Bus. Neither
asked whether it was in the middle of opening a window. So: Home, then another of these apps about ten seconds later, or one that needs longer
than ten seconds: the call ("open Settings") had already been taken, the process was stopped halfway, and nothing was left that could wake it.

**Why now and then.** All three were on GitHub's slower machines (35 s to KiteOS's start, the others 19 s), where a window takes about as long as the ten seconds;
the app before was one of the same process each time (Recorder, Screenshot). In 52054132264 the next app's call let the process go on, and the picture that
should show Settings shows Screenshot: it had only been waiting.

**On the phone** the same can happen on any start of such an app that meets the ten seconds, or that takes long because memory is short.
A second tap on the icon would have woken it.

**Mended** (`kitelife/service.py`, `kite-apphost`; rule in `BACKGROUND.md`, "One that was asked for something is let finish"):
- the app host says when it begins to work on a window and when it is done (`org.kiteos.Life1.SetOpening`), a minute at most;
- a second passes between listening for calls and pausing; a call, a window or a second start of the same app in it puts the pause off;
- any other app that was called or started again within a minute and is at work in that second gets another ten seconds.

**Cost:** two small D-Bus messages for each app that is opened, one second more before each pause. No timer or process that stays. Nothing on laptops.

**Tests:** `test_opens_slowly` (Background apps, real scopes and freezer) and four in `tests/life/test_service.py`; `only=opens` of the Image workflow: Settings
asked for at sixteen moments around the pause, in the real image.

## 2. "The new PIN signs in" gave up waiting for Home: the test, mended
Run 52039633727. Its picture `13-open-again` shows "Choose a new PIN" with "One moment..." where the good runs show the pad. The test waited for `open=yes`,
which kite-crypt says as soon as the recovery key has opened the home; the new PIN is written after that, and only then does the pad come back. On that
slow machine the test typed the PIN before, into nothing. It now waits for the page.

## 3. Main's full tests, started 12:55
MAINRUNS

## What the image's test keeps from now on
- When an app shows no window: which processes are stopped, where in the kernel each one waits, `kite-life status`, the compositor's state, the app host's Python
  stacks, the last four minutes of the journal ("... did not come" in the report).
- "How long each app took to its window", with the time of a fixed piece of work beside it, which says how fast the machine was.

## Runs
| What | Without the mend (`wip/slow-red`, deleted) | With it |
|---|---|---|
| Background apps, `test_opens_slowly` | 52068085351: a window that takes 14 s never comes (45 s waited), also asked for 8.0 and 9.7 s after leaving | 52068088827: all come, after 14.1 and 6.1 s, which is what they need |
| Image, `only=opens`, 16 times | 52066224813: five of the 16 asked for 10.0 to 10.9 s after Home take 44 to 50 s | 52066228512: 7 to 15 s each |

In the image the app came after all: the program that starts it gives up after 30 s and asks once more, which lets the process go on. On a slower
machine it is paused again before it is done; that is the 90 s of the three failures.

## Only the phone can tell
Whether a minute is enough for Settings' first window with memory short, and how long the apps really take.
