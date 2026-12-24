# How KiteOS feels on a phone

The owner, 25 December 2026: not KiteOS's shell and apps as they are, but a shell made for the phone and every KiteOS
app adapted to it, as designed (`docs/design`), with good UX and good animation. This page is the rule for all of it.

## Where things live
- `kiteos/src` is KiteOS 2026.12.16, imported with git subtree. It is ours to change here; kite-os itself is not touched.
- New phone code goes into **new files and packages** (`kiteos/src/packages/kite-mobile`: shell, phone apps, the phone
  half of kiteui). Existing apps are changed **in place, in small steps, behind `kitemobile.active()`**: on a laptop they
  must look and work as before, and a later KiteOS release must still merge.
- One look: KiteOS's own colours, accent, icons, Inter. No second design language.

## The screen
- 1080 x 2220 at scale 3: **360 x 740 logical**, always whole-number scale (sharp, and the least work for GTK). The design
  is drawn at 390 x 844: keep its sizes, take the difference out of gaps and list length. Everything must work from
  360 x 640 to 430 x 932, and in landscape without anything out of reach.
- System areas: status bar 36 at the top, gesture bar 24 at the bottom. Content scrolls under both; controls never sit there.
- With the keyboard up the focused field and the main action stay visible.

## Touch and layout
- Targets at least **48 x 48**, 8 apart. Nothing that destroys is next to what is used often.
- **Main actions in the lower half.** Tabs are a floating pill at the bottom, truly centred; lone round buttons sit 16 from
  the edge and never push it off centre.
- One column. A list and its detail are two pages, never two panes. Hover does not exist: whatever a tooltip or a
  right click did on the laptop has a visible way or a long press here.
- Type: page title 30 (shrinks to 20 when scrolled), section 13 semibold, body 16, second line 13, nothing under 12.
  Contrast 4.5:1, also over wallpapers. Large text (130 %, 160 %) wraps or shortens with an ellipsis, never overlaps.
- Menus and choices come up from the bottom as **sheets**: grabber, title, rows of 56, drag down or tap outside to close.
- Undo instead of "are you sure" wherever undoing is possible.
- Every page has its empty, loading, offline and failed state, in plain words with one next step.
- Everything has an accessible name; the order of focus follows the page.

## Gestures (the compositor owns the edges)
| Gesture | Does |
|---|---|
| up from the bottom | Home; from Home: Start (all apps) |
| up from the bottom and hold | Task view |
| left or right along the bottom | the app before or after |
| in from the left or right edge | Back: closes the topmost sheet, page, then app; the bubble shows it |
| down from the top, left half / right half | notifications / Quick settings |
| long press on Home | edit Home |
- Side strips 16 wide, bottom strip 24 high. Back needs 24 of movement, mostly sideways; a tap in the strip reaches the
  app; a pen never triggers it.
- **Every gesture follows the finger 1:1 from its first pixel, can be reversed and can be interrupted at any time**, also
  while the last animation is still running. On release: projected end = position + velocity x 0.15 s; past the middle it
  completes, else it returns, starting with the finger's speed.

## Motion
**The compositor moves, apps draw.** GTK draws with the processor: an animation that redraws a large GTK surface every
frame will stutter on this phone. So:
- Windows, sheets over the whole screen, shades, Start, Task view, the keyboard and page changes are **moved, scaled and faded
  as textures by the compositor** (plug-in `kite-mobile-motion`). Their content is drawn once before, not during.
- Inside GTK only small things move: a switch, a ripple, a progress ring, a card up to a third of the screen.
- Budget: 16.6 ms a frame at 60 Hz; the compositor's share at most 6. No live blur in motion: blur once, small, and keep it.
- Nothing moves when nothing happens. No endless animation except a spinner that means work, for its duration.

| Motion | How |
|---|---|
| Release of a gesture, app to Home, Home to app | spring, damping 0.86, response 0.36 s, takes over the finger's speed |
| Sheets, shades, Start | spring, damping 1.0 (no overshoot), response 0.30 s |
| Page forward / back | 240 ms, new page from the right by 30 % with a fade; back is the same, reversed |
| App opens | grows out of its icon; a plain page in the app's colour with its icon shows **at once**, and the app's first frame fades in over 120 ms |
| App closes to Home | shrinks into its icon if that is on the page, else to the middle and fades |
| Small states (switch, chip) | 150 ms, `cubic-bezier(.2,0,0,1)` |
| Press | feedback within one frame: 97 % size or a tint; release 180 ms |
| List: item added, removed | 200 ms, neighbours close the gap |
| Lock | the card fades up 200 ms; wrong PIN: three shakes of 8 px, 300 ms, with a haptic |
| Rotation | one cross-fade with a turn, 250 ms |
- **Reduced motion** (Settings, Accessibility): every movement becomes a 120 ms fade. **Battery saver**: no blur and no
  parallax; times stay the same, so the phone feels the same.
- **Haptics** through feedbackd: a light tick at a gesture's point of no return, on switches and long press; none for plain taps.
- Something visible answers within 100 ms; anything that takes over 400 ms shows that it works; over 2 s says what it does.

## Proof
Every screen has a test in CI that opens it at 360 x 740 (light, dark, 160 % text, keyboard up where there is a field) and keeps the
picture; somebody **looks** at each. Motion is filmed frame by frame in the headless compositor and checked by numbers: follows
the finger, no jump at release, no frame that shows neither the old nor the new. Speed on the real chip is only
measured on the phone, and is not claimed before.
