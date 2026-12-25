# Lessons for the desktop from the phone kit

Checked against kite-os on 25 December 2026 (release 2026.12.16). Best first.

## 1. Pictures of every window in GitHub's build, checked by numbers

- **What:** each push opens KiteOS's apps in a headless Wayfire, photographs them in light, dark and large text, and fails when words are
  cut off or unreadable, something reaches out of the window, or a button has no name. The owner sees fewer small faults after a
  release; the pictures show a change without starting a computer.
- **Evidence:** `tests/mobile` here: about 45 screens in 110 pictures take about a minute on GitHub's free arm64 machine, with a software
  screen (`vkms`) and llvmpipe; two to four minutes with everything. On KiteOS's unchanged apps it found real faults at once (lesson 2).
- **In kite-os today:** `tests/rig`, `tests/clock-ui`, `paint-ui` and `notes-ui` take such pictures by hand; no workflow does, and nothing
  measures contrast or cut words.
- **Change:** tests only, medium: take `inside.py`, `probe.py` and `checks.py`, laptop sizes (1366 x 768 at 1, 1920 x 1080 at 1.25), and
  leave out the touch sizes. Risk: a red run for a matter of taste, so begin with words, contrast and names only.
- **How to check:** put a grey word on a grey card: the run must name it.

## 2. Two contrasts under 4.5:1, and icon buttons without a name

- **What:** the calculator's + − × ÷ keys in light mode are the accent on its own soft fill: 3.4:1 with the default wallpaper. Muted words on
  the page (Clock's note under the alarms, the recorder's hint, the Text Editor's status line) have 4.45:1. Both are hard to
  read in sunlight. And a screen reader calls most icon buttons "button".
- **Evidence:** measured in the pictures of run 51651492411 here: `#2a71ea` on `#d4e1f5`, `#6f7072` on `#f0f3f7`. The buttons:
  `kiteui.round_button` sets only a tooltip, which GTK 3 gives a screen reader as a description, not as the name.
- **In kite-os today:** `kite_muted` is the text colour at 62 % (`kite-ui.css`); `kiteui.py` never calls `get_accessible()`.
- **Change:** kite-shell, small: `kite_muted` at 70 %; accent-coloured words from a colour that is made readable on the soft fill
  (`kitemobile/look.py`, `readable()`, ten lines; the dark mode has this already in `kitetheme.dark_accent`); `round_button` and
  `pill_button` set the accessible name from the tooltip, without the key in brackets. Risk: none seen; muted text gets slightly darker.
- **How to check:** the numbers with any contrast tool; Orca says "Back" on Settings' and Music's buttons.

## 3. Lists that glide as on a phone, for touch screens

- **What:** on a laptop with a touch screen a flicked list goes on as far as one expects from a phone, a second flick adds to the first, and it
  ends without the slow creep at the end.
- **Evidence:** GTK 3 slows a list by friction alone, with factor 4 (its `gtkkineticscrolling.c`), so a flick at 1,000 px/s ends after 250 px;
  phones go 400 to 500. `kitemobile/scroll.py` and `curves.py` replace it for touch only: 370 px, and a fixed drag that ends it. How
  it feels has not been tried by hand yet: wait for the phone.
- **In kite-os today:** GTK's own kinetic scrolling (`kitetouch.py` only switches it off while a finger holds something).
- **Change:** kite-shell, medium: `Kinetic` for the scrollers kiteui makes. Risk: it has to live beside `kitetouch.py`'s rules (hold to grab).
  A gesture that takes a finger over must also take back the mouse press GTK made of it (`kitemobile/touch.py`), or the row under it
  is pressed when the finger lifts.
- **How to check:** `tests/mobile/behave.py` has the checks; then the Fujitsu.

## 4. App icons of one size to the eye

- **What:** in Start, the dock and Task view a round, a flat and a narrow icon look equally large and stand in the middle by weight.
- **Evidence:** `kitemobile/widgets.py`, `visual()`: the area an icon covers and its centre, worked out once from its picture; scaled by at most
  12 %, moved by at most 4 %. The owner asked for it on the phone's dock.
- **In kite-os today:** icons are drawn in one square size; `artwork/icons` gives each its own outline.
- **Change:** kite-shell, small, or better in the generator (`kite-icons.py`), so that every program gets it. Risk: icons of other makers have
  a full square and would shrink; only KiteOS's own names.
- **How to check:** a row of Clock, Files, Phone and Music, squinting.

## 5. A slow app keeps the room it was given for the on-screen keyboard

- **What:** when the on-screen keyboard comes up, or a window is snapped, a program that is slow to redraw no longer jumps back to its old size
  with its text field under the keys.
- **Evidence:** Wayfire waits 100 ms for a program to draw its new size (`core/transaction_timeout`). GTK 4 took longer in the tests here; it
  then showed its old size once more, Wayfire took that for its wish and sent it back (run 51670608472: configure 424, then 680 after
  100 ms). With 700 ms the window stayed small (run 51672214738).
- **In kite-os today:** nothing sets the option, so it is 100 ms. That it happens on the Chromebook has not been tried.
- **Change:** kite-shell, small: `transaction_timeout` in what `kite-shell-config` writes, 300 to 700. Risk: resizing beside a program that
  hangs waits that long; `kite-hang` watches those.
- **How to check:** Chromebook, a GTK 4 program, a field at the bottom, the on-screen keyboard: ten times.

## 6. A colour asked for in the wrong state restyles everything below it

- **What:** `context.get_color(Gtk.StateFlags.NORMAL)` in a `draw` handler makes GTK 3 change the widget's state for a moment, and with it look up the
  style of every widget inside anew, at each frame. On a laptop: less processor time while something with such a handler moves.
- **Evidence:** GTK 3.24's `gtk_style_context_get_property` (push_state, pop_state); no widget is ever in the state 0, as the text direction
  is a flag too. Measured here: a scrolled list of 200 rows took 73 ms a frame with one such call on the scroller, 3.7 without (runs 51735429182
  and 51738454794). On a widget with nothing inside it costs little.
- **In kite-os today:** `kitefiles/view.py` (twice, for each icon that is drawn), `quick.py`, `swatches.py`, `kitesettings/widgets.py` (twice), `oskview.py`,
  `kite-phone`, `kitemachines/ui_vms.py`. Most of them are small widgets; Files' is the one worth measuring first.
- **Change:** kite-shell, small: `get_color(context.get_state())`. Risk: a widget that is switched off then has its paler colour.
- **How to check:** `perf top` while Files scrolls: `gtk_css_*` must not be on top.

## 7. A pressed row in a long list stays grey while a finger scrolls

- **What:** in a long list the row under the finger keeps its pressed look until the finger lifts, also while it scrolls.
- **Evidence:** `kitetouch._unpress` looks at 400 widgets, the deepest first, so the pressed row of 200 was past the limit (pictures of run 51738454794; where it begins depends on what is in a row).
- **In kite-os today:** the same code.
- **Change:** kite-shell, small: row after row first, as in `kiteos/src` here. Risk: none seen.
- **How to check:** the Chromebook, Files' list view with 300 files: hold and scroll.

## 8. GTK's scroll bars wake a hidden window twice a second

- **What:** a window that is covered or minimised just after it was scrolled goes on waking up every half second.
- **Evidence:** GTK 3.24's `gtkscrolledwindow.c`: the timer `maybe_hide_indicator` ends only in the fade's last frame, and a hidden window gets no frames.
  Seen with strace in the phone's shell; the kit's own bar has 0 wake-ups in 4 s.
- **In kite-os today:** GTK's bars everywhere. How often it happens on a laptop has not been measured.
- **Change:** kite-shell, medium: `kitemobile.scroll.Bar` where only fingers and touchpads scroll; a mouse needs a bar it can take hold of. Or small: stop
  the fade when a window is covered, if `kite-rest` can tell. Measure first.
- **How to check:** scroll in Settings, cover it at once, `strace -c -p` for ten seconds.
