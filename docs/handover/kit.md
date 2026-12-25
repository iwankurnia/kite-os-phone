# Hand-over: the phone kit's second step (25 December 2026, unfinished)

The kit (`kiteos/src/packages/kite-mobile`, guide: [MOBILE-KIT.md](../MOBILE-KIT.md)) is merged to main. On `wip/mobile-kit` a second step
was begun and paused in the middle. Nothing has ever run on the phone; every number is from GitHub's arm64 machines, painting in software.

## 1. Scrolling: 17.7 ms for a frame, cause unknown
- `fling` in `tests/mobile/perf.py`, gallery `long` (200 rows), 360 x 740 at scale 3: **3.3 ms** in the middle without the plug-ins (run 51655779532),
  **17.7 ms** with them (run 51677772257). Different commits and machines: not yet compared on one commit.
- Guesses, none proved: (a) the time is waiting, as the compositor paints with the same four cores; (b) the compositor keeps the window's
  buffer longer, so GTK makes a new one of 9.6 MB for each frame and copies the last one into it.
- From memory of GTK 3's code, to be checked: it paints the whole page area for each scrolled frame, from its own cache, and sends all of it. So
  even 3.3 ms may be too much on the A8, and the compositor uploads a screen a frame.
- The way I would go if that is so: while a list glides, show its content as Wayland subsurfaces painted ahead in strips, and move only those
  (`kitemobile/motion.py` shows how the kit speaks Wayland beside GTK). Not begun.

## 2. The stall of 0.5 to 0.75 s after an app opens
- Seen as a finger's event that the compositor takes that long to answer ("the compositor was busy for ... ms"); the app itself was idle. Not seen
  without the plug-ins. The tests now wait for it (`Session.caught_up()`), so they no longer show it.
- Guess: 16 to 24 frames of the opening are queued in llvmpipe and still being painted. Not proved.

## How to measure
- `gh workflow run mobile.yml --ref wip/mobile-kit -f only=perf`: only the measurements, one machine. Result: the log's step "Measurements" and
  `perf/perf.json` in the artifact `screens`. Wait with `tools/ci-wait RUN`, never in a loop.
- `glides()` compares the same list without plug-ins, as on the phone, and less one plug-in at a time. `work_ms` is the processor's own time in a
  frame (compare with `median_ms`: the rest is waiting), `painted` and `sent` are parts of the screen, `buffers_made` tells about guess (b).
- `opening()` samples the compositor's threads while an app opens: own thread against painting threads, and a quarter of the pixels. Is guess 2
  right, the painting threads have the time and it shrinks with the pixels.

## Half done, never run
- `tests/mobile/perf.py`, `probe.py` (`Counter`), `inside.py` (`without=`, `used()`): both measurements above.
- **Terminal's keys** (Esc, Tab, Ctrl, /, -, arrows, away), written, only the sums tried by hand: `keymodel.py` (`tools`, `control`, `strip`, `height(purpose)`),
  `keyboard.py`, `osk.py` (D-Bus method `Keys("terminal")`), `oskclient.opens_for(widget, keys)`, `kiteui.tap_types(widget, "terminal")`,
  `kite-terminal`. Tests for it: `test_keys.py`, `typing_toolkits.py` (`terminal`). The board is 288 high there, else 280.
  Ctrl and a letter go out as the control character in `commit_string`; that VTE takes it is an assumption the test must prove.
- Not begun: a limit in CI for the cost of a frame; the list of draft findings that remain when the media and calls branches are merged.

## Runs
- Last green: Phone screens 51677772257 and Motion 51677772268 (both a5fd7dc1), KiteOS tests 51675916510 (b5659ec2).
- Last red: Phone screens 51675916626 (b5659ec2), from the stall; mended in the tests, not in its cause. Image 51677772322 (a5fd7dc1) is red
  too; the image track looks after that workflow.
- Started and still queued when this was written: 51730128764, only the measurements, first version (`glides()` without `opening()`).

## Next three steps
1. Read run 51730128764: compare `work_ms`, `median_ms` and `buffers_made` of "without plug-ins" and "phone"; that decides between (a) and (b).
2. Mend the cause, then put limits for `work_ms`, `painted` and `buffers_made` into `perf.py` (they depend less on the machine than ms).
   Then run `opening()` for the stall.
3. Push without `[skip ci]`, so that Typing tries Terminal's keys and KiteOS tests try the changed `kiteui.py`; look at `typing/terminal-ctrl.png`.
