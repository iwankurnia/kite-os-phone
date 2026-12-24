# Lessons from the phone's gestures and movement

Sources named here are in KiteOS's `compositor/kite-wayfire`, checked at 2026.12.16.

## 1. Film the compositor in CI and check by number
- **What:** a test plug-in that is the finger, the clock and the camera: time goes on by one refresh for each frame, each frame is kept, and a script
  checks that things follow, do not jump, end exactly and never show an empty place. A second run throws windows, fingers and requests at the
  compositor in random order with the address sanitiser.
- **Evidence:** built and running (`tests/film`, `motion.yml`): a screen by `vkms` on GitHub's runners, about 6 minutes. It found a dozen faults in this
  track that reading had not. Only software drawing: it proves behaviour, never speed.
- **In kite-os today:** `meson test` for the plug-ins' sums; looking at them needs the rig in Docker, by hand. `build-compositor.yml` starts no Wayfire.
- **Change:** `tests/` and a workflow; small for the frame (it can be taken over as it is), medium for scenes of Task view, Alt+Tab, peek, snapping.
  Risk: none for users.
- **Check:** break kite-overview's last frame by a pixel; the run must fail.

## 2. Task view without a copy of every window
- **What:** a window that is one surface can be drawn from its own memory; no copy at full size for each open window.
- **Evidence:** the phone does so (`kite-motion-picture.hpp`, `direct()`), seen in the films; the saving is a sum, not measured: 8 MB for each maximised
  window at 1920 x 1080, and one full-screen copy less for each when Task view opens.
- **In kite-os today:** `kite-overview-picture.hpp`, `capture_t::refresh()` always draws into a texture of its own.
- **Change:** kite-wayfire-plugins, medium: only for windows without a title bar of ours, a pop-up or a video surface. Risk: the pixel grid at 125 %
  (Task view's first frame has to be as sharp as the desktop).
- **Check:** memory of `wayfire` with ten windows in Task view, before and after; the first frame at 125 %.

## 3. Count late frames
- **What:** each movement keeps how many frames it had, how many came late and how long the slowest took; nothing is measured while nothing moves.
- **Evidence:** `kite-motion-trace.hpp`, tested; wlroots' `present` event gives the real moment on the screen.
- **In kite-os today:** no such count; "it stutters" on the Chromebook can only be seen.
- **Change:** kite-wayfire-plugins, small: the trace in kite-animate and kite-overview, asked by `kite-wf call`. Risk: none.
- **Check:** open Task view on the Chromebook with a build running; the count must show it.

## 4. Movements by whole refreshes
- **What:** a frame's moment is a whole number of refreshes after the one before, not the clock when its painting happened to begin.
- **Evidence:** expected, not measured: painting begins up to some milliseconds early or late, and a window then moves by uneven steps.
- **In kite-os today:** `kite-animate.cpp` (`progress()`) takes the clock at each frame.
- **Change:** kite-wayfire-plugins, small (`frame_clock_t`, 30 lines, tested). Risk: a screen that changes its rate; it falls back to the clock.
- **Check:** by eye on a slow window opening, and with lesson 3.

## 5. The lock screen's first picture
- **What:** Wayfire puts the lock surface up while it is still empty. With `enable_opaque_region_damage_optimizations` what a surface draws is
  repainted only where it was seen before, so its first picture is not repainted: the screen keeps what it showed until something else moves.
- **Evidence:** filmed (`locked` in `tests/film/scenes.py`, Debian's Wayfire): the app stayed on the screen over five frames after the lock screen had
  drawn, and the next damage anywhere cured it. `kite-mobile-motion` repaints the whole screen once when something changes under the lock.
- **In kite-os today:** the same option is on (kite-shell). The curtain of `12-locked-until-drawn.patch` hides the desktop, so it would be a black
  screen and not a leak; the login of `kite-cover` may hide that too. Not seen there: a suspicion with a cause.
- **Change:** kite-wayfire, one line in `session-lock.cpp`: damage the output when the lock surface has got its size. Risk: none.
- **Check:** lock with a program that draws once and never again; its picture must be there at once.
