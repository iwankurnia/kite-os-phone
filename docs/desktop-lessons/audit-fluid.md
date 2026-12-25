# Lessons from the fluidity audit

Every movement of the phone was filmed on this laptop's graphics chip (Intel, not in software) and looked at frame by frame, 26 December 2026.
Checked against kite-os at 2026.12.16.

## 1. The turn of the screen is drawn as its own mirror picture
- **What:** when a tablet or a convertible is turned, `kite-rotate` draws the old and the new picture upside down, and at the end the picture jumps over
  into its place. The movement is quick and both fade, so one sees only that "something flickers". It also begins at once, and for a fifth of a second one sees
  half a screen of old windows on black; and in the middle both pictures are half transparent, so it goes through the dark.
- **Evidence:** films (`tests/mobile/fluid`, group `turn`, camera behind the post hooks); the last frame of the turn differs from the next one by 23 of 100, now by 0.
  In framebuffers the first row is the screen's top, `glm::ortho(-h/2, h/2)` puts it at the bottom.
- **In kite-os today:** `compositor/kite-wayfire/src/kite-rotate.cpp`, line 235, the same code. (HANDOFF says "tried on the Fujitsu: direction right": the direction was, as
  the whole picture was mirrored.)
- **Change:** the three changes in this repository's `kite-rotate.cpp` and `kite-turn.hpp` can be taken over as they are: y goes down; the new picture lies opaque under the
  old one; the old picture stands until every window as wide as the screen has another width, 0.6 s at most. Plug-ins, small. Risk: a program that never answers holds the turn for 0.6 s.
- **Check:** on the Fujitsu, `wf-recorder` and step through the turn; or the film.

## 2. Notes scrolls at half the cost
- **What:** a page's picture that lies between two pixels is mixed from four of them for every pixel of the screen, in each frame of a scroll. On whole
  pixels it is copied.
- **Evidence:** 38 ms of processor time for a frame of 1080 x 2220 became 15 (31 frames became 60 in the same second; kite-notes, this laptop).
- **In kite-os today:** `kite-notes`, `kitenotes/canvas.py`, `_draw()`: `cr.set_source_surface(surface, 0, 0)` at `y - self.sy`, any fraction.
- **Change:** two lines (round `x` and `top` to 1/scale factor; `FILTER_NEAREST` for the picture that has the right size). Small, no risk seen.
- **Check:** scroll a full page with `perf stat -p`; ink must stay sharp and not tremble.

## 3. A camera that counts
- **What:** the film camera (`tests/film/kite-reel.cpp`) now tells for each frame what the compositor's thread worked, how much was repainted and how many pixels were copied
  from programs to the chip. The last number is the same on every computer, so it can be a limit in a test: it found whole-screen repaints that nobody saw on a fast chip.
- **Evidence:** Start's list copied the whole screen in each frame of a scroll (15 screens a fling, now 4), notifications 25 (now 6).
- **In kite-os today:** nothing counts it. Start, Task view, the notification panel and Quick settings are GTK surfaces of the same kind.
- **Change:** the plug-in and `tests/mobile/fluid/film.py` for the VM or a headless session; medium. No risk for users.
- **Check:** film Start's scroll on the desktop; more than one screen's worth a frame means the whole surface is repainted.

## 4. Each new widget lays out and paints its whole window again
- **What:** in GTK 3, `set_parent()`, `set_text()` of a label and a transition of `font-size` ask for a new layout of everything up to the window, and that paints all of it.
  In a list that makes rows while it scrolls, that is every frame. Rows made beforehand, and titles that are drawn smaller instead of set smaller, cost nothing.
- **Evidence:** the first quarter of a second of a fling in Files and Music had frames of 35 ms (two screens copied each), now none (`kitemedia/longlist.py`); Settings' pages had four
  frames of 50 ms because their title got smaller by CSS (`kitemobile/widgets.py`, `Title`).
- **In kite-os today:** expected, not measured, wherever rows come while one scrolls (Start's all-apps list, App Centre's lists filled bit by bit).
- **Check:** `GTK_DEBUG=updates` while scrolling: the whole window flashes when this happens.
