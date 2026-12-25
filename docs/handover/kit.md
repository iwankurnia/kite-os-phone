# Hand-over: the phone kit's second step (25 December 2026)

The kit (`kiteos/src/packages/kite-mobile`, guide: [MOBILE-KIT.md](../MOBILE-KIT.md)) is merged to main; the second step is on `wip/mobile-kit`. Nothing has
ever run on the phone; every number is from GitHub's arm64 machines, painting in software.

## 1. Lists that glide: found and mended
- **The 17.7 ms were not real.** 12 to 14 ms of them were the test's own look at every widget at each layout (`probe.too_wide`), added between the two runs
  that were compared. The plug-ins had no part in it (run 51730128764: 15.6 ms without them, 16.4 with), nor waiting, nor buffers (none was made).
- What was real: GTK's scroll bar laid the window out again for each step (that is what called the test), and 3.7 to 4.0 ms a frame for painting the whole
  window and sending 9.6 MB. On the A8 perhaps 12 to 16 ms, and the compositor's upload on top: an estimate, not measured.
- Mended: the kit draws a scroller's bar itself (`scroll.Bar`), and a `Page` that glides is moved by the compositor (`kitemobile/strips.py`): 1.0 ms a frame,
  3.1 with a new strip in it, 0.22 of a screen sent. Table and explanation in the guide, "What it costs".
- On the way: a colour asked for in another state than the widget's restyles all of its content (73 ms a frame); mended all over `kite-mobile`.
- `perf.py` has `LIMITS` and fails beyond them.

**Only the phone can tell:** whether three layers instead of one stay under the compositor's 6 ms on the Mali-G71 (`kite-mobile/frames`; `KITE_STRIPS=0` compares),
whether frames keep the screen's beat, and what it saves in milliamperes. In software such a frame takes the compositor 75 ms, so in GitHub's
pictures a page moves in few, large steps. If the graphics chip cannot do it, `KITE_STRIPS=0` in the session's environment is the way back.

**Not covered:** scrollers that are no kit `Page` (a conversation in Messages, Text Editor, laptop pages through `adapt.py`): GTK moves them, at 3.0 to 4.0 ms.
`kitemedia/under.py` speaks the same Wayland requests with code of its own; one of the two could go.

## 2. The stall after an app opens: the software renderer, and only that
Measured with `opening()` (`only=why`), run 51738454794: while an app opens the compositor's own thread works 20 ms, its painting threads 2,140 ms, until 1.6 s after
the start. With a quarter of the pixels they work 520 ms, a quarter, until 0.87 s; with four threads instead of two the same 2,150 ms are done by 1.1 s.
18 frames, none late, 0.3 ms each of the compositor's own time. So nothing of ours waits; the phone's graphics chip has not been measured.

## 3. Terminal's keys: dropped
The media branch has them in Terminal itself. The kit's half is taken out again. Checked: Terminal's two rows stand above the open keyboard
(`typing_toolkits.py`, 8 px clear, and in the picture `typing/terminal-typed.png`).

## 4. GTK's timer of half a second: gone
`scroll.Bar` has one timer that ends it. 0 wake-ups in 4 s after a glide. It is in every `Gtk.ScrolledWindow` of a phone program, through `Kinetic`. The shell's own
`look.scroller()` (wip/mobile-shell) is not needed any more, and does no harm. With a mouse there is no bar to take hold of.

## 5. Little room
- On its side the keyboard is 192 high instead of 280, its tools in a column at the right; page and sheets leave out title row, foot and buttons then
  (`Page.set_low`, `Sheet.fit`, `Frame.low`). Pictures: `gallery-ask-across`, `gallery-fields-across`.
- A sheet is as high as its words are once they wrap (`Scroller.do_get_preferred_height_for_width`): `gallery-long-words-sheet`, 160 %.

## How to measure
- `gh workflow run mobile.yml --ref BRANCH -f only=perf`: only the measurements; `-f only=why`: a profile of the app with names, and `opening()`.
- `tests/mobile/why.sh GOOD BAD` looks for the commit between two that made a glide dearer (not used yet: the older commits need the older container).
- The test machine's compositor paints in software: compare counts and the app's own time, never frames a second.

## Open right now
1. **A row stays pressed (grey) while a finger holds a scrolled page**, until the lift. Its state really is ACTIVE; `touch._stay_up` does not take it off, so
   either no target is known or another row is meant. Perhaps older than the strips. Red in "Touch": "... and looks the same", the only 6 failures of 92.
2. **`soak.py` is red now and then** ("KB each" over 48: Troubleshoot 53, Appearance 80; 10 and 1 on main). Measured over 68 openings: no memory grows, and with strips
   the program holds 9 MB less than without. But one `strips.Picture` object an opening stays in Python: find who holds it.
3. The answers to both should be in run 51747994742 (`only=why`, lines with GROW).
4. **Take out again when they are answered:** `tests/mobile/grow.py`, `--grow` in `lay-over.sh`, the "told" and "lit" parts of `probe.py` ("strips"), the extra
   `ask("strips")` in `behave.pictures`; in `mobile.yml` the step for `why` has to run `tests/mobile/why.sh` again.

## Runs
On 998e4f93, all but the two points above: KiteOS tests 51743961006, Phone apps 51743960886, Motion 51743960907, Calls and texts 51743960889 green; Phone screens 51743960865
red in parts 1 (point 1) and 4 (point 2), no finding in 199 screens. The strips themselves have run in all of them.

## Next
1. The phone: glide through Settings' list with `kite-mobile/frames`, with and without `KITE_STRIPS=0`.
2. A conversation in Messages as a page with strips, when the phone says that they are worth it.
