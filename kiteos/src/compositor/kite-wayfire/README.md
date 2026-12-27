# kite-wayfire: KiteOS's own Wayfire plug-ins

Built against Debian 13's Wayfire 0.9 (`wayfire-dev`) and packaged as
`kite-wayfire-plugins` by `scripts/build-compositor.sh [OUT_DIR]` (run as root
on Debian 13, as build.sh's container does). The package Depends on
`wayfire (>= 0.9.0), wayfire (<< 0.10~)`: a plug-in only loads into the
Wayfire ABI it was built for, so a Wayfire update past 0.9 needs a rebuild
(and a look at the API).

## The phone's lessons (0.5.43, 2026-12-26)

- `kite-touchpad`: a short tap is no right click because the compositor was busy: the lift that is already there is heard before a still finger counts as held (docs/lessons/shell.md, shell 8).

What the phone project (kite-os-phone) learnt about the compositor, brought here: `docs/lessons/compositor.md`.

- **A press of the power button lights a dark screen here and now** (`kite-power-key`, `light()`), whoever darkened it and whatever else
  is wrong: Wayfire's idle plug-in heard no input while a program kept the screen awake (kite-wayfire's patch 17 mends that too).
  `kite-power-key/screen-on` does the same on request.
- **Copies to the graphics chip do not pile up** (`kite-damage`): while a window has the screen to itself, or the screen is dark,
  Wayfire draws no frame, and Intel's driver kept every copy of what drew behind it. 400 pictures of a maximised window drawn in the
  dark: 818 MB before, 190 now (tests/film, `copies_wait`). The lock screen is copied in parts too, not whole for every blink.

- **Movements go by whole refreshes** (`kite-beat.hpp`, `kite-frame-clock.hpp`; kite-animate and kite-overview): a frame stands for a
  whole number of refreshes after the one before, not for the moment its painting happened to begin.
- **Late frames are counted**: `kite-wf call kite-overview/frames` and `kite-animate/frames` (`'{"clear": true}'` starts anew) say
  for each of the last 64 movements how many frames it had, how many refreshes were missed and the longest wait. A
  listener on the screen's own news while something moves; nothing otherwise. The first use of it: the first Task view of a session
  showed 5 of its 15 frames (a shader compiled, fonts and the apps' index read in the middle of the movement). That is done once now,
  4 s after the desktop has come up: 12 to 14 frames, 0 or 1 late, on the same computer with an empty shader cache.
- **Task view shows a window from its own memory** when it is one surface drawn pixel for pixel for this screen (KiteOS's apps at
  100 %): no copy, no drawing of it again. `kite-overview/state` says for each window whether it is `copied`. Eight maximised windows
  on 1366 x 768: 13 MB while Task view is open instead of 64. A window that closes is copied before it goes (`keep()`).
- **The previews over the taskbar leave out the app's own name** (`kite-window-title.hpp`), and an app's id with a `/` in it is no icon.
- **Films** (`tests/film`): Wayfire runs headless with an account's settings and these plug-ins, a client in plain colours does what a
  scene says, time goes on by one refresh for each frame, and every frame is checked by number. `.github/workflows/films.yml`; by hand
  `docker build -t kite-films tests/film`, then `container.sh OUT [SCENE ...]` in it (see the workflow).

## Task view like GNOME's overview (0.5.40, owner 2026-12-22)

Owner: "please do research how gnome task viewer look and behave, please implement the same to our task viewer". What GNOME
does and what KiteOS takes from it: `docs/notes/gnome-task-view.md`. `kite-overview` is new and takes the place of Wayfire's
`scale` and of `kite-scale-titles` (gone; its history is in git): see "kite-overview" below.

## A dot for the pen (0.5.38, owner 2026-12-19)

Owner: "make pen cursor become dot instead of mouse cursor ... I mean everywhere". `kite-pen-dot`: while a pen is in use
the pointer is a dot 6 px across (dark, with a 1 px light ring, so it shows on white pages and dark windows; the eraser end
a ring 10 px across, open in the middle), in every app and on the desktop. When the pen leaves the screen
the dot goes and nothing is drawn; the first mouse or touchpad event brings the normal pointer back, the app's own included
(an I-beam over text). Fingers change nothing (Wayfire hides the pointer for them as before).

- **The dot is the cursor's own picture** (`wlr_cursor_set_buffer`), not something drawn in the scene: it moves with the
  cursor the pen moves, on the hardware cursor plane where there is one, and the compositor draws and damages nothing for
  it. The picture is made once per screen scale, sized so that the screen shows it pixel for pixel (wlroots turns a buffer
  of N pixels at scale S into int(N / S) logical pixels): at 125 % a 10 x 10 buffer, the dot 8 pixels across, sharp.
- **Nothing can put the arrow back:** the plug-in holds one of Wayfire's cursor-hiding references while the pen is in use.
  Wayfire 0.9 then refuses every other picture (`cursor.cpp` checks `hide_ref_counter` in both `set_cursor`s): an app's
  `wl_pointer.set_cursor`, the tablet protocol's `set_cursor` that GTK and Brave send for a pen (`tablet.cpp` passes it on as
  a pointer request), Wayfire's own "crosshair" at proximity in, a plug-in's resize arrows. References are counted, so
  Wayfire's own hiding for touch is undisturbed (it takes the dot off; the next pen event puts it back).
- **The pointer comes back right:** Wayfire gives the pointer its focus back when the pen leaves, so the surface under the
  resting cursor would get an enter (a hover where the pen was) and ask for a cursor picture that is refused; the mouse
  would then come back as a plain arrow over a text field. A shield as kite-touch's (an input-only node that answers
  `find_node_at` for the cursor's exact position only) goes up at proximity out, before Wayfire looks; the first mouse or
  touchpad event takes it down with a look, and the app gets a fresh enter and sets its own cursor. The pen coming back
  takes it down too (it stops answering before Wayfire looks for the pen's surface, and leaves the scene after the event).
  It stands aside while a finger's touch-down is dispatched and during kite-touch's `find_node_under()`.
- A tablet's puck or lens counts as a mouse. `[kite-pen-dot] enabled = false` turns it off at once (no UI).
- Order: `kite-shell-config` lists it after kite-touch and kite-edge, before kite-hang (`OWN_ADDONS`).
- Rules and picture in `src/kite-pen-dot-state.hpp`, checked by `tests/pen-dot.cpp` (`meson test`): the hiding reference
  stays balanced over 200 random event sequences, the shield's timing, the picture never resampled at ten scales, round,
  premultiplied, with a clear border.

Battery: no timer, no polling, nothing composited: a pen event costs a few comparisons and a look-up of the screen under
the pen, a mouse or touchpad event one comparison, and the picture is copied to the graphics chip only when it changes
(pen and eraser, a new scale). Nothing at all without a pen.

**The pen in Task view (0.5.41, 2026-12-23).** Wayfire 0.9 hands a pen's tip to apps only (`tablet.cpp`, `handle_tip`: nothing
happens without a surface under it that takes tablets), so in Task view, which the compositor draws, the dot showed but a tap
did nothing. `kite-overview` now takes the tip itself, through the same three functions as a finger (`taken_down`,
`taken_motion`, `taken_up`): a tap opens a window, a sideways pull changes the desktop, touch and hold picks a window up.
The other things the compositor draws take the pen too: see the next section.

Checked in a headless Wayfire 0.9 at 125 % with Wayfire's `stipc` test pen (a real `WLR_TABLET_TOOL_TYPE_PEN` through the
same `wlr_cursor` signals) and a GTK 3 text entry, photographed with grim after each step: I-beam with the mouse, the dot
near, moving and writing (GTK's own tablet cursor refused), nothing after proximity out, GTK's I-beam back at the first
mouse motion, the dot on the bare desktop, hidden by a finger and back with the pen, unloaded and loaded again with the
dot showing (no crash, the arrow back), switched off and on in the config. **Not tried with a real pen, the eraser end
(stipc has only a pen), Brave, XWayland apps, or a second screen at another scale.**

## The pen on title bars, Alt+Tab's card and the previews (2026-12-23)

`tablet.cpp`'s limit (the tip is for apps only) also held for what else the compositor draws: only the dot showed there and a tap
did nothing. Now `src/kite-pen.hpp`, one mechanism, serves the three plug-ins:

- **kite-decor:** tap minimise, maximise, close and a phone window's buttons; tap a bar to bring its window up; double tap to
  maximise; pull the bar to move (with the snapping at the screen's edges, off a maximised window, and to another screen); resize by
  the frame. A window follows from the place where the pen took it.
- **kite-switcher:** tap a window to go to it, tap off the card to close it. On the lift, and only when it lifts on what it was
  pressed on.
- **kite-peek:** pointing at the card lights a tile, shows its close button, peeks and keeps the card open, as with the mouse; tap
  to go there or to close; a tap elsewhere closes the card. The taskbar opens the previews for a pen resting on a button already
  (`from_touch` in taskbar.py leaves out fingers only), but the card then went before the pen could reach it.

How it works:

- **Who takes the tip:** each plug-in owns a `pen_t`, which listens after Wayfire has handled an event (the cursor is then at the
  pen) and asks what lies under a tip that lands. A plug-in takes only its own node. The topmost node is one plug-in's or an app's, so
  nothing answers twice: Task view's node and the lock screen are over these. Events are never changed or held back, so apps hear
  what they heard before.
- **Move and resize** are Wayfire's plug-ins'. They put a node of their own over the screen for the pointer's input, but with a pen
  near the pointer is switched off; `drag_t` hands the pen's movements and lift to that node, and takes it off core at once: left
  there, the resize plug-in went on resizing after the lift, and read a window that had closed (a crash). For a move, the place
  where the window is held comes from the pen (the move plug-in only knows the last mouse press or touch), through Wayfire's shared
  drag helper.
- **Awkward cases:** a pen out of reach without a lift presses nothing and drops the window where it is; a finger that lands in the
  middle does the same (the move plug-in would follow the finger), also between the press and the pull; with a finger on the screen first, a bar leaves the pen alone; a
  second pen takes over from the first; a puck or lens is a mouse and is not handled.
- **A finger's resize while a pen is near** never ended in Debian's Wayfire: the window then followed the pen, down to 9 px wide,
  and took the session with it when it closed. Mended in Wayfire (`patches/wayfire` 04 and 06), for apps' own edges too. For a
  Wayfire without them, kite-decor's frame starts no resize for a finger while any tool is near (`near_t`: pens, erasers and pucks,
  as each of them keeps the pointer switched off); an app's own edge has no such guard there.
- **A button pressed on a bar acts only when it is let go on that bar:** not when the lock screen or Task view has come over it
  meanwhile (`covered`, for the pen and the mouse; Wayfire ends a finger's press itself).
- **Alt+Tab's card hands the pointer's focus on** before it lets go of the input (`idle_node`): with a pen near core kept the card's node,
  and used it after its screen was unplugged or the plug-in unloaded.
- **Not covered:** the pen shows no hover fill on a caption button before it is pressed.

**An app's own title bar** (GTK's, so most KiteOS apps). There the tip is the app's, and the app asks to be moved or resized
(`xdg_toplevel.move`, `.resize`) with the serial of the press. Wayfire 0.9 takes only the last serial of a mouse button or a finger
(`xdg-toplevel-view.cpp`, `last_press_release_serial`), so the pen moved nothing. kite-decor answers such a request itself:

- **Who may:** only the window the pen's tip is down on, while it is down (that window's requests are listened to from the landing to the
  lift, no other's), only with a serial that its client was given for this very tip (`serials_t`), and once per tip. Everything else is
  left to Wayfire, which refuses it as before.
- **The app's tip ends properly:** it hears `up` and then `proximity_out` when the window starts to move (`end_for_app`), through
  Wayfire's own handling of a lift. Only taking the surface away would leave wlroots with a tip that is down, and the next tap would not
  reach any app.
- From there on it is the same as pulling kite-decor's bar: lift, pen lost, a finger landing, the window closing.
- Not for X11 apps (they name no serial).

Rules in `src/kite-pen-rules.hpp`, checked by `tests/pen-rules.cpp`. Battery: no timer, nothing without a pen; with one, a
comparison or two per event (kite-switcher and kite-peek listen only while their card is up), one look at what lies under the tip when it lands,
and one per movement over the previews' card.

**A finger's first pull after the mouse (2026-12-24).** After the mouse had been used, the first pull or tap of a finger on a
kite-decor bar did nothing, wherever the mouse was: kite-decor puts the cursor under the finger, so the mouse was on the bar for a
moment, and kite-touch takes it away again once the finger has landed; that leave undid the finger's press. The mouse's events now count for
nothing while a finger is on the frame (`fingered`). A finger that a swipe from the screen's edge has taken presses nothing any more:
a swipe in from the right that began on a maximised window's close button closed the window (`on_finger_moved`, connected only
while a finger is on the frame).

**A finger on Alt+Tab's card and the previews (2026-12-24).** Taps do what a click does: go to a window, close it with its X, close
the card from anywhere else. They count on the lift, on what the finger was put on, and only for the first finger (`kite-finger.hpp`). A tile
is lit only while the finger is on it, and a finger does not peek. After an X the previews stay 3 s (`FINGER_STAY_MS`; a one-shot
timer), as nothing points at them to keep them.

**A window pulled off hangs by its title bar (2026-12-24).** Wayfire holds a dragged window by a share of its box, shadow and all;
one restored in the middle of the pull is smaller and has a shadow, so it hung up to 48 px too low. `kite-place` (`keep_hanging`)
sets that share anew when the window gets its new size: the same distance from the top, the same share of the width. It is kept in
the drag's own transformer, which everybody reads.

**A pen's next tap is not lost** after something came over the app it was pressed on (Alt+Tab, minimised, an app that died):
`patches/wayfire/09-pen-lift-owed.patch`.

## The windows of a screen that goes (0.5.42, 2026-12-24)

`kite-screens` takes the place of Wayfire's preserve-output (`kite-shell-config`, OWN_PLUGINS: also in a list somebody made). That
plug-in kept the windows of a real monitor that went on a workspace set of no screen, out of reach until the same monitor was back:
a pulled cable took the monitor's windows along, and a closed lid all of the laptop's. It leaves simulated screens alone, so no rig
showed it. Without it Wayfire brings them over itself, but clamps the windows of every desktop onto the one in front.

- **A screen goes** (`output_pre_remove_signal`, whatever the reason): its windows go to the screen that has or gets the focus, on
  the same desktop, inside the work area, against the same edges, in the same order; maximised, snapped, full-screen and minimised
  ones stay that, dialogs go along. With no screen left they wait on Wayfire's NOOP-1.
- **It returns** (maker, model, serial number; any connector): on the next idle the windows nobody touched go back to where they
  were, on the desktop they are on now. A window that lost two screens in turn remembers both.
- **Touched** is a window somebody dragged, moved, resized, snapped or took to another screen. What windows do by themselves in
  the two seconds after a move, or when a taskbar or a scale changes, is not (`settle()`). In that time the taskbar follows to the
  other screen: the windows are made to fit anew, from how they stood at home. Back at home each has its old place to the pixel.
- **While the session is locked** the windows move, the keyboard stays with the lock screen (`output->is_inhibited()`).
- **An update in a running session** changes nothing until signing out (`kite-shell-config`, `until_sign_out`): preserve-output may
  hold windows then, and unloading it frees the workspace set they hang on.
- The arithmetic is in `kite-screens-rules.hpp` (`tests/screens-rules.cpp`). To see any of it in the rig, simulated screens must
  count as real: a preload library that answers `wlr_output_is_headless` for preserve-output (its source is in HANDOFF).

## Only what changed is copied (0.5.36, 2026-12-17)

`kite-damage`: an app that draws into shared memory reports which part of its window changed, and wlroots copies just that
part to the graphics chip while nobody else holds the window's texture. Wayfire 0.9 holds it (`surface_state_t::merge_state`)
without counting itself in `n_ignore_locks`, as wlroots' own scene graph does, so every commit copied the whole window. The
plug-in sets that count before each commit, when the only holders are the surface and one other, Wayfire's node
(`kite-damage-rule.hpp`, checked by `tests/damage-rule.cpp`); with anyone more, or another size or format, wlroots makes a
new texture as before.

It was visible: SWT (DBeaver) paints outside the part it reports, so rows, tabs and buttons went blank under the pointer;
a compositor that copies only the reported part never shows it. Battery: one comparison per commit, less copied; the
compositor's processor time went from 2.57 to 1.42 s over 20 s of moving the pointer over DBeaver (1920 x 1080, scale 1.25).
Can go once Wayfire marks its own lock.

## KiteOS's title bar for Qt apps (0.5.35, 2026-12-17)

Qt asks for no decoration mode (xdg-decoration `unset_mode`), so Wayfire answered with `preferred_decoration_mode`, "client",
and every Qt app drew its own small bar, learning it late enough to squeeze it into dialogs of a fixed size. `kite-decor`
(`undecided_t`) answers "server" to a window that leaves the choice open; one that asks for a mode keeps it. A Qt pop-up no
click opened becomes an ordinary window and would get a bar too: kite-qt-style makes those frameless. `kite-decor` now needs
`xdg-shell-protocol.h`, made with wayland-scanner as for `kite-hang`.

The title is semi-bold in the middle of the bar (it was on the left), as KiteOS's and GTK's own. The bar's colour is the
window's own, in front and behind: `kite-shell-config look` sends it with the accent.

## Sharp app icons in the switcher and the peek (0.5.34, 2026-12-16)

`find_icon_file` took the smallest PNG an app has (16 px, stretched on a scaled screen); it now takes the smallest
with enough pixels, else the largest. Icons are drawn on whole device pixels, and a web app's own picture gives way
to the KiteOS theme's drawing of the same name, as in the shell (kiteshell/appicon.py).

## No frame on a maximised window's edges (0.5.34, 2026-12-16)

`kite-decor` keeps its 1 px frame only on the edges a window is not tiled to (`border_on`): none when maximised, only
towards the middle of the screen when snapped. The line is see-through (8 % white, 10 % black), and the margin left for
it on a maximised window showed the window behind all round. The margins and the drawing both go by the toplevel's
`tiled_edges`, as they did for full screen. A floating window is as it was.

## Phone windows keep drawing under their own picture (0.5.32, 2026-12-13)

`kite-phone-keys` sends a KiteOS Phone window (`kite-phone-window`) its frame
callbacks 16 ms after each commit of its own surface (`kite-phone-frames.hpp`).
The phone's picture is an opaque waylandsink subsurface covering the whole
GTK window, so with `enable_opaque_region_damage_optimizations` (2.1.36)
Wayfire counted the window as covered and stopped its frame callbacks; GTK 3
then never applied a new size (the phone's display did not follow a resize)
and Edit keys... never appeared. Battery: nothing while the window's GTK side
is still; one timer per GTK commit while it resizes or the editor is open.

## Task view close buttons for a finger (0.5.31, 2026-12-13)

Every window in Task view has its close button while a finger is in use
(kite-touch's shield is up, the cursor hidden), as a tablet's task switcher
does; a tap on one closes that window. As soon as the mouse moves the shield
goes down, the buttons go, and only the window under the pointer shows one, on
hover (owner, 2026-12-13; asked for again 2026-12-22: "make sure close button
always show on touch"). In `kite-overview` it is `for_finger()`: the buttons
come with the picture as it opens and stay through a slide between desktops.

## Top-edge swipe over full-screen apps (0.5.30, 2026-12-13)

`kite-edge` recognises a one-finger swipe DOWN from the top edge of the
touch screen, for the tablet layout's status bar over a full-screen app (as
on an Android tablet; owner, 2026-12-13). The top strip is watched only when
a client switched it on with `kite-edge/top` `{"on": true}` (reply
`{"result": "ok", "top": true}`), somebody watches `kite-edge/watch`, and the
topmost window on that output's current workspace is full screen (no title
bar to keep safe); otherwise the touch is the app's, as before. It goes off
by itself when the last watcher disconnects. The rules are the bottom
edge's, downwards (`edge_t::TOP`, `tests/edge-swipe.cpp`); events are the
right edge's (`"edge": "top"`, begin/move/end/cancel, speed positive
downwards); with nobody watching it does nothing. Cost: one list of the
workspace's windows per touch-down in the top strip, only while it is on.

## Previews of covered windows stay live (0.5.29, 2026-12-12)

KiteOS's wayfire.ini (kite-shell 2.1.28) turns on
`workarounds/enable_opaque_region_damage_optimizations`, so a window hidden
behind others gets no frame callbacks and does not make the screen repaint
(a browser animating behind another window had kept the screen at 60 frames
a second). A preview (`kite-preview.hpp`: kite-peek, kite-switcher,
and, in its own form, kite-overview) makes its own render instances, so `refresh()` now
computes the whole window as visible for them: the window keeps drawing,
and its damage reaches the preview, for as long as the preview lives. No
cost while no preview is shown.

## Touch gestures (0.5.13, owner 2026-12-07)

- `kite-edge` (new, built with the IPC plug-ins; `kite-shell-config` lists it
  right after `kite-touch`): one finger swiped in from an edge of the touch
  screen. It starts in a strip 3 mm wide at the very edge (from the output's
  physical width, 10 to 40 px) and counts after 10 mm inwards, at least 1.5
  times more inwards than sideways, within 700 ms (`kite-edge-swipe.hpp`,
  `tests/edge-swipe.cpp`). Until then the touch is the app's. Then the app's
  touch is cancelled (`kite-touch-cancel.hpp`, the same cancel as the long
  press, also through a menu's grab) and the finger's motion is IGNOREd.
  Bottom edge up: Task view; right edge left: the notification centre, which
  follows the finger (events on `kite-edge/watch`, answered by
  kiteshell/gestures.py; `kite-shell-action` without a watcher); left edge
  right: Back, Android style (owner, 2026-12-07). A floating Back bubble
  (kiteshell/backbubble.py: a layer-shell OVERLAY strip with no input
  region, made on the first swipe, unmapped between swipes) comes out of the
  edge at the finger's height and follows it; past the commit line (12 mm in
  from where the finger went down, `commit_mm`; recognition is at 10 mm) its
  arrow fills with the accent. Back is decided only by the plug-in, only on
  the lift and only past the line (`edge_swipe_t::commits()`): then one
  XF86Back key (`KEY_BACK`) goes to the app in front (no pointer button 8
  as well: nothing goes back twice). Pulled back towards the edge first and
  lifted, or a second finger: nothing, and the bubble slides away. "The app
  in front" (0.5.13 fix, owner 2026-12-07): the 3 mm strip usually lies over
  the desktop (a layer-shell surface that takes the keyboard when touched)
  or the wallpaper, not over a window that is not maximised, so the
  touch-down moved the keyboard to the desktop and Back went there. Now the
  window that had the keyboard on that output is recorded before Wayfire
  handles the touch-down (else the topmost window on the current workspace;
  layer-shell surfaces never count: `choose_back_target()`); once the swipe
  is recognised it gets its keyboard back (`focus_raise_view`, as a focus
  request), the key goes out only while it (or a dialog of it) has the
  keyboard, and a swipe that does not commit leaves the keyboard where it
  was (`refocus_on_recognition()`, `back_end()`, `tests/edge-swipe.cpp`).
  The desktop's touch is cancelled at recognition, before any lift, so the
  swipe selects nothing there and it never keeps the keyboard. Left-edge events carry `x`, `y`, `armed`, `threshold` and, on
  `end`, `commit`; without the shell Back still works, with no bubble. The
  touch stays taken from the app from recognition on. Off in Touchpad
  mode, in Task view and on the lock screen. Wayfire's own `edge-swipe`
  activator does not fire for one finger, hence the plug-in.
- The long press (`kite-touchpad`, Touchscreen mode) follows the touch rule:
  held still 500 ms (14 px) the touch is HELD and nothing is sent; moved on
  past the drag threshold (4 mm, at least 16 px, as `ui/kitetouch.py`
  `drag_px()`) the app drags; lifted without that, the app's touch is
  cancelled before Wayfire hands the lift on and the right click goes out at
  the finger (`longpress_t`, `tests/touchpad-gesture.cpp`). The lift's own
  time decides, not the timer alone: on a busy computer the timer ran out
  before a short tap's lift was read, and a menu opened. A touch another
  plug-in has taken (`kite-touch-mark.hpp` `taken()`, Task view) is left
  alone.
- Task view (`kite-overview`, `kite-taskview-touch.hpp`,
  `tests/taskview-touch.cpp`): a tap is a click; a sideways swipe takes the
  desktops along; touch and hold picks the window up (it flashes and lifts by
  4 %), it follows the finger, shrinks over a desktop's thumbnail and is
  dropped there or on a neighbour. Held and lifted in place: it goes back, no
  menu.
- Battery: no timers but the existing 500 ms one-shot per touch (long press,
  Task view hold); a few comparisons per touch event; one small IPC message
  per motion only while a right- or left-edge swipe follows the finger. The
  Back bubble costs nothing at rest (unmapped); during a swipe one move per
  motion, then a 140 ms slide or fade on the frame clock (none with Reduce
  motion).

## No hover from a finger (0.5.13)

Owner: "make sure there is no hover thing when I use the touchscreen". Wayfire
0.9 hides the cursor picture while touch is used (`cursor.cpp`,
`set_touchscreen_mode`) but leaves the mouse pointer's focus where it was, and
any change in the scene makes it look again under the hidden cursor
(`pointer.cpp`, `on_root_node_updated`). kite-decor put that cursor under every
finger 0 (0.5.11's drag fix) and kite-touchpad under a long press, so the
widget just tapped got a real `wl_pointer.enter`: a stuck highlight, its
tooltip, the taskbar's hover previews.

- `kite-touch` (new; `kite-shell-config` lists it right after `ipc` when it
  is installed, so its listeners run after kite-decor's and before
  kite-hang's): once Wayfire has handled a finger going down, an input-only
  node at the front of the root's DWIDGET layer answers `find_node_at` for
  the cursor's exact position, so it becomes the pointer focus and the
  surface that had it gets a leave. While a touch-down is dispatched it
  stands aside within a pixel of that finger (where kite-decor has put the
  cursor) and keeps the pointer anywhere else; it never takes a touch, and
  comes down at the first mouse, touchpad or pen event (pre-event signal),
  so the enter and the event reach the surface under the cursor as before.
  A long press's right click (kite-touchpad's virtual pointer) takes it
  down too; it goes up again when the last finger lifts. Touchpad mode is
  left alone. The pointer and pen listeners are connected once, in init (a
  comparison per event while the shield is down), so they keep their place
  before kite-hang's. Rules in `src/kite-touch-shield.hpp`, checked by
  `tests/touch-shield.cpp` (`meson test`).
- `src/kite-touch-mark.hpp`, shared with the other plug-ins: a flag on core
  while the shield is up, a signal when it goes up or down, and
  `find_node_under()`, a scene lookup with the shield standing aside.
  `kite-hang` looks up what a touch or a click on a frozen window lands on
  with it (so taps after the first, and a click with no motion before it,
  are still swallowed and ask to close, whatever the plug-in order);
  `kite-overview` shows no title or hot close button from the hidden
  cursor's position while the shield is up; `kite-peek` works
  out its hovered tile only while the card has the pointer.
- `kite-decor`: the cursor it puts under the finger for the move plugin's
  grab point goes back where it was in the post-event signal of the same
  touch-down (the move plugin follows the finger itself from then on). That
  listener is connected while the touch-down is handled, so it runs after
  kite-touch's: the shield holds the pointer before the cursor goes back,
  and the surface under the resting mouse gets no enter and leave per tap.
- `kite-touchpad`: after a long press the hidden cursor goes back where it
  was once Wayfire has handled the last finger's lift (the same late
  post-event listener; the menu stays where it opened).

The shell's taskbar previews and the Task view button's desktops flyout also
ignore the enter GTK 3 makes from a finger (`taskbar.from_touch`: crossing
mode TOUCH_BEGIN/END or a touch-screen source device).

Cost: no timer, no polling. A touch-down or lift costs a few comparisons and
one scene update (one look under the cursor); the first pointer event after
touch removes the node (one more look), any other pointer event costs one
comparison. Nothing else without a touch screen.

Left as it is: while Wayfire handles finger 0's touch-down, kite-decor's
cursor is under the finger and the shield has to stand aside there (or the
touch would land on it), as it is not up at all on the first tap after the
mouse was used. A scene change in that moment (a window raised by the tap)
can give the tapped surface a brief enter, taken back when the shield rises
at the end of the same touch-down.

## Not responding (0.5.12)

`kite-hang`: a window whose program stops responding is shown as in Windows.
The program is pinged (`xdg_wm_base.ping`, `_NET_WM_PING` for X11 windows that
list it in WM_PROTOCOLS) only when the person uses it: a click or a key press
(at most once per program every 2 s), the keyboard going to one of its
windows, an attempt to close one. Never on a timer. An unanswered ping
(`[kite-hang] timeout_ms`, 5000, for Wayland apps, set on wlroots' xdg-shell;
wlroots' fixed 10 s for X11) marks every window of that program (a Wayland
connection, or an X11 pid; kite-apphost's apps share one):

- a veil over the window, white at 50 % (light) or black at 40 % (dark and
  mixed, read from `[kite-overview] pill_color`), and a "Not responding"
  pill near the top in Task view's pill colours and font; it fades in over
  150 ms, at once with `[kite-animate] reduce_motion`;
- kite-decor's title reads "Title (Not responding)" and its close button
  asks instead of closing (`src/kite-hang-mark.hpp`: a mark by name on the
  view, and `kite::hang::close_request_signal` on core);
- clicks, touches and keys for the window are dropped (`swallow_input`, on),
  with their releases; title bars, the compositor's and the shell's keys
  (keys are dropped after Wayfire's bindings, in
  `pre_client_input_event_signal`) and Super+drag still work;
- a click into it, its close button or `[core] close_top_view` (Alt+F4)
  sends `close-asked` to the shell, which shows "Close the program?"
  (`kiteshell/hang.py`, `hangdialog.py`).

It responds again at the first commit on one of its windows, or when the 5 s
recheck (running only while something is marked) finds the last ping
answered (wlroots keeps only the wait: `ping_serial` / `pinging`). A close
attempt whose ping then times out asks for the dialog by itself.

| Method | Data | Answer |
|---|---|---|
| `kite-hang/watch` | `{}` | then events `{"event": "kite-hang", "state": "hung"\|"responding"\|"close-asked"\|"gone", "reason": "click"\|"close", "view": {"id", "pid", "app-id", "title"}}` |
| `kite-hang/state` | `{}` | `{"hung": [ids], "views": [view, ...]}` |
| `kite-hang/ping` | `{"id": n, "close": bool}` | `{"hung": bool}`; pings that window's program (with close: a timeout asks for the dialog; already hung: `close-asked` at once) |

The rules are in `src/kite-hang-state.hpp` (no Wayfire), checked by
`tests/hang-state.cpp` (`meson test`). wlroots' xdg-shell header needs
`xdg-shell-protocol.h`, which wayfire-dev does not ship: meson makes it with
`wayland-scanner` from `wayland-protocols` (both added to
`scripts/build-compositor.sh`). The `_NET_WM_PING` atom is private to
wlroots' XWM; it is read from the first members of `struct wlr_xwm` as in
wlroots 0.18.x, only after two checks against public fields agree with that
layout (otherwise X11 windows are not pinged). `kite-shell-config` adds the
plug-in after `ipc-rules` when it is installed.

Cost: nothing while nothing happens. A click or key costs a set lookup and,
at most every 2 s per program, one ping; while a window is marked, one
commit listener on it, one 5 s timer for all, and 150 ms of frames for the
fade.

## Touch screens and Task view drops (0.5.11)

- `kite-touchpad` (loaded only on computers with a touch screen): Touchpad
  mode turns the screen into a touchpad through a virtual pointer, and in
  Touchscreen mode a still half-second long press becomes a right click. The
  gesture rules are in `src/kite-touchpad-gesture.hpp`, checked by
  `tests/touchpad-gesture.cpp`. See docs/DESKTOP2.md.
- `kite-decor`: a finger drag of a title bar no longer jumps to the old mouse
  position; the hidden cursor is put under the finger before Wayfire's move
  plug-in records the grab point (left alone in Touchpad mode).
- Dropping a window on a desktop's thumbnail in Task view moves it there (now
  `kite-overview`'s own doing).

## A drag raises the window under it (0.5.10)

`kite-drag-raise`: hold a drag (a file, text, a picture: the Wayland data
device) over the part of a window that shows from behind others, and after
`[kite-drag-raise] delay` ms (700, as the taskbar's drag-over-a-button) the
window comes to the front. It listens to the seat's `start_drag` and the
drag's `focus` signal (wlroots), not to pointer motion, so nothing runs while
nothing is dragged; during a drag there is one one-shot timer. The window is
raised, not focused (the keyboard and the drop are left alone). The window the
drag started in, layer-shell surfaces, pop-ups and windows kept above or
below never come up. The timing rule lives in `src/kite-drag-hover.hpp`
(no Wayfire) and is checked by `meson test` (`tests/drag-hover.cpp`).

## Dark and mixed mode (0.5.9)

The plug-ins have no dark switch of their own. The shell's theme engine
(`kite-shell theme_mode` light|dark|mixed, `theme_shell` light|dark;
kiteshell/thememode.py) writes the colours through kite-shell-config, and
mixed mode is the dark set for these surfaces (title bars and overlays dark,
app content light):

| Option | Light (default) | Dark |
|---|---|---|
| `[kite-decor] active_color` / `inactive_color` | the accent's page colour, both | #202020, both |
| `[kite-decor] text_color` / `inactive_text_color` | #1B1B1B / #6E6E6E | #FFFFFF / #9A9A9A |
| `[kite-decor] border_color` | #000 at 10 % | #FFF at 8 % |
| `[kite-switcher] card_color` / `text_color` (+ `accent_color`) | #F3F3F3 / #1B1B1B | #2C2C2C / #FFFFFF |
| `[kite-peek] card_color` / `text_color` | #ECECEC / #1B1B1B | #2C2C2C / #FFFFFF |
| `[kite-overview] backdrop_color` / `pill_color` / `text_color` | the window colour a step darker, #FFFFFF, #1B1B1B | #181818, #2C2C2C, #FFFFFF |

Colours in wayfire.ini are written `\#RRGGBBAA`: an unescaped `#` starts a
comment and Wayfire keeps the old value.

Every option is watched (an option-changed callback): a change marks the
textures dirty and damages what is on screen, so each bar, card or label is
drawn again once, at the next frame, and nothing at all while it is hidden.
No timer, no polling. Whatever is not an option follows the surface it is
drawn on (`kite::preview::is_dark`, relative luminance under 0.5), so the
light defaults give exactly the light look of 0.5.8:

- hover and pressed fills: black at 6 / 9 % on a light surface, white at
  6 / 9 % on a dark one (caption buttons; a hovered peek tile is the card
  lightened instead of darkened);
- hairlines (the cards' 1 px line, the pictures' edges, the tile close
  button's ring): black at 8-10 % on light, white at 8-10 % on dark;
- shadows (window, cards, Task view pills and close button) 1.8 times as
  strong on dark, as Windows 11's dark flyouts, since a light-mode shadow is
  lost against a dark desktop; kite-decor's two shared shadow pictures are
  made again only when the scheme flips;
- Task view's tile close button rests as a #3A3A3A circle with a white X on
  a dark pill (#F3F3F3 with a #1B1B1B X on light); red #C42B1C under the
  pointer and #A82518 pressed in both, as the title bar's close and the peek
  close button;
- the selection ring's inner 1 px line is the pill colour (white, or #2C2C2C);
  the ring itself is the accent, which also redraws live;
- minimised pictures fade towards the card colour, whatever it is; the
  muted desktop label in the peek card is the title colour at 66 % (light)
  or 55 % (dark: #A0A0A0 on #2C2C2C).

kite-animate draws no colour of its own (it fades and scales the window with
its bar), so there is no light flash on open or close in dark mode;
kite-magnifier draws nothing; the Task view desktop pictures are rendered on
a clear background, so the shell's strip behind them sets their colour.

## kite-animate

Windows 11's window motion, in place of Wayfire's `animate`:

| Action | What it does | Option (default) |
|---|---|---|
| Open | grows from `start_scale` to full size around the centre while fading in | `open_duration` (180 ms) |
| Close | shrinks to `start_scale` while fading out (a snapshot of the window is shown, its surfaces may be gone) | `close_duration` (150 ms) |
| Minimise | shrinks and moves to the taskbar button while fading; restore is the reverse | `minimize_duration` (220 ms) |
| Menus, tooltips (unmanaged views) | fade in and out | `menu_duration` (100 ms) |

Also `enabled` (true), `reduce_motion` (false: fades only, for Battery saver),
`start_scale` (0.92), `minimize_scale` (0.2: the smallest a minimising window
gets when its button is tiny). Every option is read when an animation starts,
so `kite-shell-config set kite-animate KEY VALUE` applies at once. A duration
of 0 turns that animation off.

All of them use Windows 11's decelerate curve, cubic-bezier(0.1, 0.9, 0.2, 1)
(`src/kite-easing.hpp`; `tests/easing-table.cpp` prints and checks it).

The minimise target is the rectangle a panel sets through the
foreign-toplevel protocol (Wayfire keeps it as the view's minimise hint);
without one, the window goes to the bottom centre of its screen.

Not touched: layer-shell surfaces (the bar, Start, pop-ups, notifications;
they animate themselves). Maximise, restore and snapping are the `grid`
plug-in's own crossfade (`[grid] type = crossfade`, `duration = 200`): it
already moves and resizes the frame smoothly, so it is configured, not
duplicated.

### How it stays cheap and safe

- Nothing is connected while no window animates: each animation adds one
  pre-render hook to its view's output and removes it the frame it ends;
  damage is the animated view's box only (the transformer's update).
- An animation holds a reference to its view, so a view destroyed
  mid-animation stays valid until the animation is dropped. It is dropped
  when the view leaves its output, when the output is removed, when the view
  unmaps during anything but its close animation, and when the plug-in
  unloads. Finished animations are freed on the next idle, never inside their
  own hook or signal handler.
- A second animation on the same view (close while opening, restore while
  minimising) starts from the pose the first one had reached.
- Minimising a dialog that has a parent is not animated: Wayfire refuses it.
  A minimised window closes unseen; one closed while it flies to its button
  vanishes on the way there.
- When an animation is dropped, the whole area it drew on is repainted once,
  so no stale picture of the window can stay behind.
- Build with `-Dcpp_args=-DKITE_ANIMATE_VERBOSE` to log each animation's
  start and end (`kite-animate: start ID` / `drop ID`); otherwise these are
  debug-level lines.

### wayfire.ini

```
[core]
plugins = kite-animate autostart command kite-decor ... (animate and decoration removed)

[kite-animate]
enabled = true
reduce_motion = false
start_scale = 0.92
open_duration = 180
close_duration = 150
minimize_duration = 220
menu_duration = 100

[grid]
duration = 200
type = crossfade
```

The `[animate]` section can go (or stay; it is unused while `animate` is not
loaded). Loading both plug-ins would animate windows twice.

### Building by hand

```
apt-get install wayfire-dev g++ meson ninja-build pkg-config
meson setup build --prefix=/usr && ninja -C build && meson test -C build
ninja -C build install
```

## kite-decor

The title bar for windows that do not draw their own (foot, some Qt and SDL
apps, X11 apps under XWayland that ask for a frame), in place of Wayfire's
`decoration`, which draws a dark bar with a large white title. It matches
KiteOS's GTK title bars and Windows 11:

- a light bar, `title_height` (32 px), in `active_color` / `inactive_color`
  (#f3f3f3 / #fafafa), rounded 8 px at the top while the window floats and
  square when it is maximised or tiled;
- the title in `font` (Inter 10), `text_color` / `inactive_text_color`
  (#1b1b1b / #6e6e6e), left-aligned 12 px in and ellipsised; no app icon;
- minimise, maximise/restore and close on the right, 46 px wide and as
  high as the bar, 1 px glyphs drawn with cairo, a square hover fill (#000 at
  6 %, pressed 9 %), close red #c42b1c with a white glyph (pressed darker);
  the buttons run edge to edge, the last one to the window's right edge (a
  lit cell covers the frame line, so the red follows the rounded corner);
  dialogs with a parent get no minimise button;
- a 1 px frame in `border_color` (#000 at 10 %); the frame and a 6 px
  invisible margin outside it resize (with the resize cursors), as does the
  top 3 px of the bar outside the caption buttons; drag the bar to move it, double click it to maximise
  or restore; right click does nothing (Wayfire has no window menu);
- `ignore_views` (a matcher, `none`) lists windows that get no bar.

The bar is drawn with cairo into a texture only when its title, focus, size,
tiling, hovered or pressed button, or an option changes, and only the bar is
damaged then. Nothing runs per frame. Options apply live (dark mode: see
"Dark and mixed mode" above).

A floating window gets a soft shadow, the same as GTK's own windows with
the Fluent theme (`decoration`: 0 1 3 / 0 16 18 / 0 11 23 px at 10, 15 and
13 %; behind, `decoration:backdrop`: 0 1 2 / 0 3 4 / 0 1 6 px), so a
window with this bar (foot, the polkit prompt, X11 and Qt apps) looks like
the others. None when maximised, tiled or full screen. The shadow is two
small textures (178 px square, focused and not) made once for all windows
per output scale and drawn in nine pieces round the frame, the corners as
they are and the edges stretched, so a resize costs no new blur; its inside
is cleared, so a see-through window does not show it. It reaches 40 px out
and takes no input. Cost: where the window's area is repainted anyway, eight
more textured quads (a GTK window's shadow is part of its own buffer and
costs about the same); nothing runs while idle.

## kite-place

Keeps every window's title bar on screen (the Wayland version of the X11
desktop's kite-window-guard). A separate plug-in, not part of kite-decor,
because it must also guard windows that draw their own title bar.

- When a window opens taller or wider than the work area, it is resized to
  fit (each side clamped, never below the app's minimum size plus the
  frame) and centred; when even the minimum does not fit, its top-left goes
  to the work area's top-left. Runs on the idle after the map, so after
  Wayfire's `place` has centred it.
- For every floating window, on map, on any geometry change (the app resizes
  itself or asks to move), on an output change and on a work area change:
  the top never above the work area, the top 32 px never below it, and
  `keep_visible` (100) px of the width inside it.
- During a drag with `move`, only the top rule applies; during an
  interactive resize nothing is corrected. Maximised, tiled, full screen and
  minimised windows are left alone.
- An app that answers the fit with a size still larger than the work area
  is fitted once more (not only moved).
- A new window that would open exactly over another one (same top-left, as
  `[place] mode = center` puts windows of one size) is moved 24 px down and
  right, as often as needed; out of room, a new diagonal starts at the top
  of the work area, a step further right each time (as Windows cascades).
- Desktops: a window belongs to the desktop under its centre and is kept in
  that desktop's work area, so windows on other desktops are never pulled
  onto this one. Nothing is corrected while scale (Task view), vswitch (the
  desktop slide), expo, vswipe or wsets is active, nor when a window kept
  its size and moved by a whole number of screens onto a desktop that exists
  (a desktop switch, "Move to"): those are the compositor's own moves, and a
  correction in the middle of one could drag a window onto the wrong
  desktop. When such a plug-in ends, that screen's windows are checked once.
  Positions are worked out from the pending geometry, so a move asked for
  by someone else and not applied yet is never undone. A window found on a
  desktop that does not exist (any more) goes, whole, to the nearest one
  that does, at the same place, instead of being squeezed against the edge.
- At a scale such as 125 % a floating window is put on whole screen pixels
  (`whole_pixels`, on). Wayfire 0.9 draws a window exactly where its logical
  place says: at 125 % only one place in sixteen is sharp, and anywhere else
  an app's own sharp picture is mixed with its neighbouring pixels. What is
  lined up is the app's surface, not the window's edge (KiteOS's frame is
  1 px and 32 px, an app's own shadow whatever it is), by at most 2 px, when
  the window opens, at the drop of a drag, after a resize and when it moves
  itself. After opening, a resize by the user or a change of scale its size
  is rounded too, by at most 2 px, only for an app that draws at the
  screen's scale. Not on a screen the scale does not divide evenly
  (1366 x 768 at 125 %, 1920 x 1080 at 175 %): Wayfire stretches the whole
  picture there and no place is sharp. The arithmetic is in
  `src/kite-pixel-grid.hpp`, checked by `tests/pixel-grid.cpp`.

  Measured 2026-12-18 in a headless Wayfire, 1920 x 1080 at 125 %, Brave
  showing a checkerboard of single pixels (share of them still pure black or
  white): 0 to 1 % before, 100 % after opening, moving, dragging, resizing
  and changing desktop; the same at 150 % and on a turned screen. X11 apps are
  sharp too with kite-wayfire (`patches/wayfire`, 2026-12-22); with Debian's
  Wayfire they are drawn at 100 % and enlarged.

Found in the rig: Wayfire 0.9 with GTK already fits an app that only asks
for a big default size; what kite-place adds is the case of a minimum size
bigger than the screen (a GTK window with a 1000 x 900 minimum opened at
y = -101 without it, y = 0 with it), and every later move or resize that
would lift the title bar off the screen.

## kite-overview

Task view. Sources: `kite-overview.cpp` (the plug-in), `-layout.hpp` (where
everything is: `tests/overview-layout.cpp`), `-rules.hpp` (motion, swipes,
desktops coming and going, search: `tests/overview-rules.cpp`), `-draw.hpp` (the shader),
`-picture.hpp` (the windows' and the wallpaper's pictures), `-parts.hpp` (icons,
titles, the scene node), `-mark.hpp` (kite-edge's finger).

**Nothing real is moved.** Per screen one node at the front of the WORKSPACE
layer, under the taskbar (TOP) and the shell's search field (OVERLAY), paints
the whole picture. It is opaque: Wayfire draws nothing below it and the windows
under it rest. Every window's surfaces (shadow and title bar too) are rendered
once into a texture, then only where they changed; the texture is cut on the
screen's pixel grid (`kite-pixel-grid.hpp`), so with Task view 0 % open the
picture is the desktop pixel for pixel and it comes and goes unseen. Pictures
are made smaller by averaging (the shader, up to 8 x 8 readings), so small text
stays legible. A desktop is switched for real (`set_workspace`) when its slide
begins; the windows below jump unseen.

**One progress value** (0 the desktop, 1 Task view) and one scroll value (which
desktop is in the middle) place everything; keys animate them, three fingers on
the touchpad, two fingers sideways, a finger on the screen and a finger from the
bottom edge set them directly. The plug-in listens to the touchpad's swipes
itself; sideways with Task view shut is `vswipe`'s.

**Desktops are the user's** (owner, 2026-12-23: "it always show, dont automatically remove empty, can add new workspace even the
previous is empty"). The row of thumbnails is always there, also with one desktop, each with its name under it. "New desktop" at its
end adds one, however empty the others are; a window dropped on it, or between two thumbnails, gets a new one. The X on a thumbnail
(under the pointer; on all of them while a finger is in use) takes one away, its windows go to the desktop before it (the first one's to the
next); the last one has none. A click on a thumbnail goes there and shuts Task view, as before 2026.12.11; a click on a desktop's card
beside the one in the middle goes there and stays. Nine at most, then "New desktop" is gone. Nothing else changes how many there are:

- `add_desktop()` and `close_desktop()` are the only two ways, for the pointer, the keys (over IPC) and the taskbar's flyout. A desktop
  that is closed while something slides, or while Task view shuts, waits in `doomed` until that is over (`tidy_now()`): Wayfire's `vswitch` must
  not lose a desktop in the middle of its slide. The one on screen, closed with Task view shut, first slides to its neighbour.
- The number and the names are the shell's to keep (`desktop.json`, `kiteshell/desktops.py`): it tells the plug-in at the start of the
  session (`desktops {"names": [...], "start": true}`) and writes down every change it hears of. A shell that starts again in the
  same session gets the row as it is. A file that cannot be read, or without the list, takes no desktops away; Settings' "Reset the
  desktop" tells the plug-in itself (`kite-shell-config`, `forget_desktops()`). `[core] vwidth` counts only for the moment before that, and without the plug-in; when something
  else sets Wayfire's grid, `on_grid` puts it back.
- The row is centred, so it moves when one comes or goes. After a click in it, it is held (`hold_row()`) so that "New desktop", or the next X, lies
  under the pointer for the next click, until the pointer leaves the row (a finger: 1.5 s, a one-shot timer). After the X of the last
  desktop it is the X of the one before (`hold_shift()`). While things slide, a quick second click at the same place that would hit something
  else does nothing (`same_click_t`, 0.7 s): it was meant for the same button.
- Names: a click or a tap on the name, a right click on the thumbnail, a finger or the pen held on it, F2. The plug-in sends `rename` with the
  place, the shell shows the field there. On narrow thumbnails (a screen held upright) "4" and "New" stand for "Desktop 4" and "New desktop".
- Rules in `kite-overview-rules.hpp` (`without()`, `insert()`, `place_in()`), places in `-layout.hpp`, checked by the two tests.

**A pen near the screen points** as the mouse does (`pen_over()`): the X on a window and on a thumbnail shows for it.

**Several screens** share one row of desktops, and it is the plug-in's (`desks`),
never read back from a screen: every set of windows is made as wide as the row.
A new screen starts with as many desktops as the others, on the same one. When
something else changes one screen's desktop, the others follow.

**Screens come and go under an open Task view** (owner, 2026-12-24: "fix Task view closing when unplugging a screen too"). Before a
screen goes (`output_pre_remove`), `leave_screen()` lets go of everything on it: its pictures, what the pointer or a finger is on, the chosen
window, a window in the hand. No window is moved here: kite-screens does that, before or after. On the idle `settle_screens()` makes every
set as wide as the row, looks at the windows again, and tells the shell `moved` when the search field and the row have to come up on another
screen. A new screen joins the same way; another size, scale or place is drawn anew. Task view shuts only when no screen is left (also for a
moment: "only this one" to "only that one" in one go); Wayfire's stand-in (`NOOP-1`) is never used and its going changes nothing.
- **The ring and the window in the hand** wait (`chosen_before`, `held_over`) until the window turns up on a screen, now or later, and
  `regain()` gives them back after every look at the windows. The same when kite-screens takes the window home to a screen that has come
  back. The button, finger or tip is followed meanwhile: let go before the window is there, and it stays where it is.

**A window that is being moved when Task view opens** stays in the hand (owner, 2026-12-24: "fix the Task view drag between screens").
Wayfire's move plug-in holds the whole screen the pointer is on, so Task view could not come up there. `take_drag()` ends that move
through Wayfire's shared `core_drag_t` as if the button had been let go, after telling every screen's plug-in that the drag is nowhere: that
forgets the edge it would snap to and takes the preview away. `carry_on()` picks the window up at the same place and size.
Nobody else is told that the button, finger or tip is still down, so it is followed here: the mouse by listening after Wayfire has
handled its events (also over the taskbar), a finger by its events, which Wayfire goes on getting because it saw it land, the pen as in
Task view otherwise. kite-decor's pen drag notices by itself that the move is over. A window being resized is left as it is.
- **What else has a screen** when Task view opens: a slide between desktops is at its end at once (`make_way()`); one that takes a window
  along is not cut short, as vswitch would leave that window hidden: then Task view does not open, or that screen joins when it is over.
  `free_to_open()` asks before the window is taken from Wayfire's hand, so a refusal changes nothing.

**Pictures' memory:** at most about 96 MB (`PIXEL_BUDGET`); beyond that the
windows that are only seen small are kept small.

IPC: the top of `kite-overview.cpp`. Options (`[kite-overview]`): `font`,
`backdrop_color`, `pill_color`, `text_color`; they apply live, and are read as
plain text when a running compositor loads the plug-in without its metadata (an
update under way). `KITE_OVERVIEW_SLOW=20` in the compositor's environment makes
every movement 20 times slower, to look at its frames.

Battery: shut, one comparison per touchpad swipe and touch, a note of each
mouse button, finger and pen tip that goes down or up, and nothing when a
window opens, closes or changes desktop. Open and still, no
frame is drawn; a window whose contents change repaints its own place. In
Battery saver such a window rests (nothing of it counts as visible) and gets its
next turn 200 ms later: a film draws about four times a second instead of sixty.

## kite-magnifier

The screen magnifier with Windows' keys, in place of `zoom` (Super+scroll
only): `zoom_in` (Super+= / Super+Shift+= / Super+keypad +), `zoom_out`
(Super+- / Super+keypad -), `reset` (Super+Esc, only while magnified),
`scroll_modifier` (Super), `step` (1.0 = 100 % a press), `max_level` (8),
`scroll_speed`, `duration` (200 ms). zoom redraws every frame for as long as
the screen is magnified; this one only while the level changes, when the
pointer moves and when the screen changes anyway. Nothing at 100 %.

## kite-follow-focus

Focus follows the mouse: the window under the pointer gets the keyboard
after the pointer rests on it for `delay` ms (250); `raise` (false) also
brings it to the front. Shell surfaces that hold the keyboard (menus, Task
view's search) and grabs (moves, Task view) are left alone. A motion only
re-arms a timer; nothing runs while the pointer is still.

## kite-cover, and kite-splash (0.5.40)

Owner, 2026-12-22: "make sure desktop is render correctly before login page dismiss, put some loading while waiting,
do the same for login/logout, lock/unlock". The plug-in keeps a picture over everything while what is behind it is
made ready; the shell and kite-lock ask over Wayfire's IPC (`kiteshell/cover.py`):

| Method | Data | Does |
|---|---|---|
| `kite-cover/show` | `file` (a pattern with one `%ux%u`), `fade`, `limit` | shows the picture for each screen's size |
| `kite-cover/hold` | `limit` | keeps the next frame as it is |
| `kite-cover/release` | `delay`, `fade` | fades it into what is behind it |
| `kite-cover/state` | | `covered`: every screen is; `active`: any has a cover |

At the start of a session it is there from the first frame when `KITE_COVER` names a pattern (or says `plain`).
A fade is counted from its third frame, and one whose frames come later than every 45 ms is cut short: a clean cut is
better than a stutter. `journalctl -t kite-login` has a line for each cover: when it went, in how many steps, and the
longest wait between two.
Each cover goes by itself after its limit. There is no hook and no timer while there is none.

`kite-splash PATTERN` is a program, not a plug-in: it draws the same picture into `/dev/fb0` between two compositors
and ends by itself. Meanwhile it keeps the text console from drawing there (`/sys/class/graphics/fb0/state`, which
the kernel sets around sleep): greetd and logind clear it at every hand-over, which was seen as a flash. That ends as
soon as a compositor has the screen, when another terminal comes to the front, after ten seconds, and when the program
dies: a second process of its own only waits for that. The file format is `src/kite-cover-file.h`; `patches/wayfire` and `patches/cage` carry copies of
it (a test compares them), and `kitelock/cover.py` writes it.

## Not done

- The startup fade of `animate` (`startup_duration`) is not reproduced.
- kite-decor: no app icon; dragging the bar and the frame was not
  driven in the rig (it has no press-and-hold pointer tool); the resize
  cursors and every button click were checked there.

## kite-switcher

Alt+Tab, in place of Wayfire's `switcher` (its sliding, turning carousel):
as Windows 11 and KiteOS's X11 switcher, one light card centred in the work
area with a row of live window previews (wrapping to more rows, then
shrinking), each with its app icon (16 px, from the app's desktop file, the
KiteOS icon theme first, else the theme's generic application icon) and
title (Inter 10, cut in the middle) above it; the chosen one has a 2 px
accent frame (8 px corners), the card 12 px corners, opaque #F3F3F3 (no
blur, so see-through would show the windows behind), a 1 px line (#000 at
10 %) and a soft shadow. When any title is cut, a line along the bottom of
the card (at least 480 px wide then) shows the chosen window's whole title.
Minimised windows are included, after all the others (so a quick Alt+Tab
never brings back what was just minimised), their pictures faded towards
the card. However many windows there are, the card stays inside the work
area: past what even the smallest previews hold (about 140 at 1366 x 768)
the least recently used are left out. Nothing moves but the frame; the card
fades in on the windows' decelerate curve and out on Windows 11's accelerate
curve (solid, then gone; no lingering ghost), 100 ms each.

Alt+Tab opens it on the previous window (last-used order), Tab / Shift+Tab /
arrow keys move, letting go of Alt goes there (restoring a minimised
window), Escape stays, Enter or Space go now, Delete closes the chosen
window, a click or a tap of the pen goes to the window under it. A quick Alt+Tab, let go within
`show_delay` (150 ms), switches without showing the card.

IPC, for the shell's three-finger swipe (each answers the state):
`kite-switcher/next`, `/prev` (open, or move), `/commit`, `/cancel`, and
`/state` → `{"open", "shown", "selected": id|null, "views": [ids]}`.

Options: `next`, `prev` (`<alt> KEY_TAB`, `<alt> <shift> KEY_TAB`),
`accent_color` (#1A73E8; the shell can set the theme's), `card_color`,
`text_color`, `font`, `preview_max_width` (220), `preview_max_height` (150),
`show_delay` (150).

```
[core]
plugins = ... kite-switcher ...   (in place of switcher)

[kite-switcher]
next = <alt> KEY_TAB
prev = <alt> <shift> KEY_TAB
accent_color = \#1A73E8FF
preview_max_width = 220
preview_max_height = 150
show_delay = 150
```

## kite-peek

The pop-up above a taskbar button, which a Wayland panel cannot draw itself
(it gets no pictures of other windows): as Windows 11 and the X11 taskbar's
pop-up, a #ECECEC card (8 px corners, 1 px line, soft shadow) just above the
button, centred on it and kept on the screen (below it for a bar at the top),
one tile per window: icon and title at the top, a live preview 120 px high
and 160 to 264 px wide by the window's shape (all shrink together when the
screen is too narrow, down to 60 %). With more windows than that holds, the
card becomes a list of titles (icon, title, close button; 320 px columns,
filled top to bottom, as many as the room above the button needs, narrowed
to 200 px if many are needed; resting on a row still peeks), as Windows 11
does; it never leaves the screen (past about 100 rows at 1366 x 768 the
last windows are left out, and `view_ids` in the answer says which are
shown). Only the card takes the pointer, never its shadow, which reaches
over the taskbar: the neighbouring buttons stay clickable and moving along
the bar switches the pop-up. Under the pointer a tile turns grey (6 px corners)
and shows a close button (red under the pointer); a click goes to the window
and closes the pop-up, a middle click closes the window. Resting on a tile
300 ms peeks: the window is drawn at its place over the others, which fade
out (150 ms), and all is put back when the pointer leaves without a click; a
minimised window is shown the same way without being restored. Minimised
windows' previews are faded towards the card. The pop-up closes 300 ms after the pointer has
left the button (the shell calls `hide`) and the card, at once on a click
anywhere else or when its last window closes.

IPC contract (coordinates output-local, logical pixels):

| Call | Data | Answer / effect |
|---|---|---|
| `kite-peek/show` | `{"view_ids": [ids], "anchor": {"x", "y", "width", "height"}, "output": name or id (optional), "labels": {"id": "Desktop 2"} (optional, 0.5.6: drawn muted after that title, "Title · Desktop 2")}` | shows or updates it; `{"result": "ok", "view_ids": [ids shown]}`; cancels a waiting hide |
| `kite-peek/hide` | `{"now": bool}` (optional) | hides after the grace time (not while the pointer is on the card), or at once |
| `kite-peek/watch` | `{}` | this connection then receives `{"event": "kite-peek/clicked", "view_id": id}` and `{"event": "kite-peek/closed"}` |
| `kite-peek/state` | `{}` | `{"shown", "view_ids", "hovered", "peeking", "tiles": [...]}` |

Options: `card_color`, `text_color`, `font`, `preview_height` (120),
`preview_min_width` (160), `preview_max_width` (264), `hide_delay` (300),
`peek_delay` (300). In `[core] plugins` it is added (no stock plug-in to
replace).

### How both stay cheap

`src/kite-preview.hpp` is shared: a window's picture is rendered from its
own surfaces into a small framebuffer twice the size shown and drawn scaled
down, and rendered again only after that window reported damage; only its
rectangle is repainted. The card's background, titles and icons are one
cairo texture made when the layout, a title or the hover changes; kite-peek
keeps the card's shadow (two blurs) in a texture of its own, made only when
the card's size changes, never on a hover change. The cards fade in on the
windows' decelerate curve and out on the accelerate one. Nothing is
connected while the cards are hidden; a pre-render hook runs only while
something fades. When the screen a window is on is unplugged while its picture
is on another screen's card, the picture is made again on the screen the window
moves to. Building them needs `nlohmann-json3-dev` (IPC) and, for
the icons, `libgdk-pixbuf-2.0-dev`; without the first they are skipped with
a meson warning.

### Not done (kite-switcher, kite-peek)

- No hover look in the Alt+Tab card (Windows has one); clicks only.
- Only the focused output's windows (current workspace) are listed.
- Tested in the rig by injected keys and pointer (stipc), not on a device:
  speed and battery cost on real hardware are unmeasured.

## kite-keyboard

Which keyboard layout is in use, for the taskbar's "ENG" (Wayfire 0.9 tells
IPC clients nothing about layouts, and a panel never has the keyboard focus
that would bring it `wl_keyboard`'s group). Methods:

| Method | Data | Answer |
|---|---|---|
| `kite-keyboard/state` | `{}` | `{"index", "layouts": [names from the keymap]}`; index -1 with no keyboard |
| `kite-keyboard/set` | `{"index": n}` | like state; every keyboard switches |
| `kite-keyboard/next` | `{}` | like state; the next layout, wrapping round |
| `kite-keyboard/watch` | `{}` | then events `{"event": "kite-keyboard/changed", "index", "layouts"}` |

The layout in use is the seat's current keyboard's (the last one typed on).
Changes come from each keyboard's own `modifiers` and `keymap` signals
(a layout key such as `grp:alt_shift_toggle`, a new `xkb_layout`, a
keyboard plugged in); an event goes out only when the index or the names
changed. No timer; nothing runs while no key is pressed.
`kite-shell-config` adds the plug-in after `ipc-rules` when it is installed.

## kite-a11y-keys

Sticky Keys and Slow Keys, as in Windows (0.5.4; two keys, sounds and the
shortcut's question 0.5.5). Switched on with
`kite-shell-config plugin on kite-a11y-keys`; each part has its own option
(`kite-shell-config set kite-a11y-keys KEY VALUE`, applied at once):

| Option (default) | What it does |
|---|---|
| `sticky` (false) | Shift, Ctrl, Alt or Super pressed and let go on its own stays on for the next key or click (Shift then a types "A", Ctrl then C copies); pressed twice it locks, a third time it is off. Several can be latched together. A latched one is also let go when the keyboard goes to another window (Super on its own opens Start: the next letter is a search). |
| `slow` (false) | a key counts only after it has been held `slow_delay` ms; a shorter tap is dropped (press and release). A second key pressed while one waits takes its place. |
| `slow_delay` (300) | Slow Keys' delay, 50 to 2000 ms |
| `shortcut_sticky` (true) | Shift pressed five times in a row (each within 2 s of the last, nothing else between), as in Windows: with Sticky Keys on it turns them off at once; with them off it asks first (a `kite-a11y-keys/shortcut` event; the shell shows "Turn on sticky keys?" and its Yes sets the option). With nobody watching it turns them on at once. The plug-in keeps its own changes (`kite-shell-config set kite-a11y-keys sticky ...`) |
| `off_on_two_keys` (true) | a key pressed while Shift, Ctrl, Alt or Super is held down on the same keyboard turns Sticky Keys off (Windows' "when two keys are pressed at the same time"): the user can hold keys together after all (0.5.5) |
| `sound` (true) | a `kite-a11y-keys/sound` event for the shell to play: `latch` (first press), `lock` (second), `unlock` (third), and `on`/`off` when the shortcut or two keys switch Sticky Keys; a latched key used up by the next key is silent (0.5.5) |

The modifiers are the keyboard's own xkb state: a latched one goes in the
keyboard's latched mods, a locked one in its locked mods, so the window and
Wayfire's key bindings both see it (Super latched then D works). A virtual
keyboard (on-screen keyboard, `rig-keys`) sends its whole modifier state
after every key; the plug-in puts its bits back each time (in Wayfire's
modifier signal, before the state reaches the window). Slow Keys drops a
key in Wayfire's `input_event_signal` (mode IGNORE) and, once it has been
held long enough, emits the press on the keyboard's own key signal, so
Wayfire handles it as a fresh press (bindings, input method, window).

IPC: `kite-a11y-keys/state` answers `{"sticky", "slow", "slow_delay",
"shortcut_sticky", "off_on_two_keys", "sound", "latched": ["shift", "ctrl",
"alt", "super"...], "locked": [...], "waiting"}` ("waiting": a key is held
under Slow Keys); `kite-a11y-keys/watch` makes the connection receive
`{"event": "kite-a11y-keys/state", ...the same but "waiting"..., "reason":
"keys"|"options"|"shortcut"|"two_keys"}` whenever any of it changes,
`{"event": "kite-a11y-keys/sound", "sound": "latch"|"lock"|"unlock"|"on"|"off"}`
while `sound` is on, and `{"event": "kite-a11y-keys/shortcut", "ask":
"sticky"}` when Shift five times should turn Sticky Keys on. The shell's
`kiteshell/stickykeys.py` watches it: it plays the sounds
(`/usr/share/kite/sounds/sticky-*.wav` through `pw-play`, so the system's mute
silences them; Do not disturb does not, as in Windows) and asks the question.

What Wayfire 0.9 does not let a plug-in do cleanly: wlroots has already
counted a key as held, and for a real keyboard updates its xkb state after
the signal whatever the plug-in decides. So under Slow Keys a modifier counts
as held from the moment it is pressed (it changes nothing until an accepted
key comes with it), and a dropped key stays in wlroots' list of held keys
until it is let go.

Cost: with sticky, slow and shortcut_sticky off nothing is connected.
Otherwise a handler per key event and per modifier change (a comparison or
two; with Sticky Keys on, a look at the few keys held for "two keys"); a
click and a focus handler only while a modifier is latched; one timer only
while a key is held under Slow Keys. Nothing runs while no key is pressed. A
sound is one IPC message and one short `pw-play` in the shell.

## kite-power-key (0.5.27, owner 2026-12-12)

The power button for the shell (kiteshell/power.py), and the screen switched
off on request.

- `kite-power-key/watch`: the connection receives `kite-power-key/press`
  (`screen_was_off`: any output in DPMS when the key went down, read before
  the seat's activity wakes it) and `kite-power-key/release` (`held_ms`, from
  the key events' own times; -1 when no press was seen). While a watcher is
  connected the key is IGNOREd for Wayfire's bindings and the apps; without
  one it is left alone (the shell's older key binding, logind).
- `kite-power-key/screen-off`: every output SELF → DPMS, as Wayfire's idle
  plug-in does, until the next seat activity (a key, the pointer), except
  the power key's own release and anything within 300 ms
  (`kite-power-key-state.hpp`, `tests/power-key-state.cpp`).
- Touchscreen and pen off while the screens are dark (0.5.28, owner
  2026-12-12): at least one output in DPMS and none SELF or MIRROR
  (`screens_dark`), whoever darkened them (this plug-in or the idle timer;
  `output_layout_configuration_changed_signal` comes with every source
  change). Touch, tablet and tablet-pad devices are switched off with
  `wf::input_device_t::set_enabled(false)` (libinput's send-events off, so
  they cause no seat activity and cannot wake the screen) and only those
  are switched on again when a screen shows. A device plugged in while dark
  is switched off too.
- `kite-power-key/state`: `screen_off`, `down`.
- Why a plug-in: Wayfire's key binding fires after the press's activity has
  already switched an idle screen back on, so the shell could not tell
  "locked and off" from "locked and on"; and nothing else switches the
  screen off on demand (no wlopm on the ISO).
- Many buttons cannot report a hold: ACPI's Power Button and intel-hid send
  down and up together (the owner's Fujitsu: 0 ms on a 2 s hold, 2026-12-12),
  so `held_ms` is 0 there; the shell only offers a hold once it has seen one.
- Cost: one comparison per key event; a seat-activity handler only while a
  screen it switched off is off. No timer.
