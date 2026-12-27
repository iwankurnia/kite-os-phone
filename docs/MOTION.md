# Gestures and movement: the plug-in `kite-mobile-motion`

[PHONE-UX.md](PHONE-UX.md) says how the phone moves, [MOTION-CONTRACT.md](MOTION-CONTRACT.md) what apps and shell say to the
compositor. This page: how it is built, how it is tuned, what is proven.

## How it works
**One stage.** While anything moves, one node of Wayfire's scene paints the whole screen under the status bar, from pictures the windows
have drawn already. It hides what lies below, so nothing is painted twice and no covered window gets turns to draw. While
nothing moves it is off: Wayfire shows the app's window itself, and a full-screen app goes from its own memory to the screen.

**What will be is true at once.** The moment a finger lets go, the window in front, the keyboard's focus and where a touch goes have
changed; the movement catches up. Nobody waits for an animation, and the next finger takes it up where it is.

**Windows on a phone.** Every app fills the screen; the others are minimised (no turns to draw). A window that knows the protocol lies
under both bars, any other between them on a plain page of its colour. A dialog is a sheet. An app whose least width is more than
the screen's is drawn smaller to fit; two fingers zoom and move it.

| File (`kiteos/src/compositor/kite-wayfire/src`) | What |
|---|---|
| `kite-motion-tuning.hpp` | **every number that decides how it feels** |
| `kite-motion-spring.hpp` | springs, solved exactly for each step, so a late frame is late and not wrong; short fades; a frame clock without jitter |
| `kite-motion-gesture.hpp` | what a finger at an edge means, its speed, what becomes of a gesture let go |
| `kite-motion-layout.hpp` | where things are drawn; what a frame has to repaint |
| `kite-motion-paint.hpp` | paints a list of pictures front to back without overdraw; round corners and shadows without textures |
| `kite-motion-picture.hpp` | a window as it is now (its own texture, not copied), or a copy that stays |
| `kite-motion-stage.hpp`, `-pops.hpp` | the stage; small cards that grow and fade in place |
| `kite-motion-protocol.hpp` | the compositor's side of `kite_motion_v1` |
| `kite-motion-trace.hpp` | counts late frames |
| `kite-motion-rehearsal.hpp` | uses every drawing program once, unseen, before anybody can touch anything |
| `kite-motion-phone.hpp` | what is in front, on its way, in hand |
| `kite-mobile-motion.cpp` | the plug-in around it |

The first four are free of Wayfire and have unit tests.

## Whose touch it is
| Strip | High or wide | The system's after | Else |
|---|---|---|---|
| bottom | 24 | 3 up or 6 sideways | a tap is the app's |
| sides | 16 | 6 inwards, 1.2 times more than up or down, within 350 ms | scrolling, a tap, a long press are the app's |
| top | 36 | 4 down | the app's |

The app hears of every touch at once and gets `wl_touch.cancel` when the system takes it. Movement counts from the first pixel, what
recognising took included. A pen is no touch and starts nothing. On the lock screen every gesture is off.

## Tuning
All in `kite-motion-tuning.hpp`. The ones to try first on the phone:

| | Value | Larger means |
|---|---|---|
| `MOVE` (cards) | damping 0.86, response 0.34 s | response: slower; damping under 0.8 bounces |
| `SHEET` (sheets, shades, Start, keyboard) | 1.0, 0.30 s | |
| `CATCH` | 1.0, 0.18 s | a card taken in flight takes longer to fit the finger |
| `HOME_RANGE`, `SHEET_RANGE` | 0.40 of the height | a longer pull is needed (its middle decides, with speed x 0.15 s added) |
| `TASKS_AT`, `TASKS_SLOW` | 0.25 of the height, 140 a second | `TASKS_SLOW`: Task view comes sooner, also when it was not wanted |
| `BACK_COMMIT` | 24 | |
| `CARD_SHRINK` | 1.15 | the card gets smaller sooner under the finger |

A card is where it goes (98 %) after 0.2 to 0.3 s; the last pixels take up to 0.5 s on the longest way. PHONE-UX says nothing over
400 ms: to the eye that holds, by the clock those last pixels do not. A spring that is slower than 20 a second within its last pixel goes on at one of the
screen's own pixels a frame (`landing`): it was put to its end from up to three of them away, and everything on the screen took a small step as it came to rest.

## For the shell
**In the phone's `wayfire.ini`** (`kiteos/src/compositor/kite-wayfire/phone.ini` is the list the films run with): `kite-mobile-motion`; never beside it
kite-animate, kite-decor, kite-place, kite-overview, kite-edge, kite-peek, kite-switcher, kite-screens, kite-touchpad, grid, move, resize or
vswitch: they move the same windows. The plug-in `input-method-v1`, or no
text field is ever heard of: KiteOS's keyboard speaks it. `[workarounds] enable_input_method_v2` stays off, it switches that plug-in off.
Options of `[kite-mobile-motion]`: `reduce_motion`, `text_scale`, `font`, `bars` (namespaces of status bar and gesture bar: over everything,
gone while an app is full screen), `keyboard`, `bubble_color`, `bubble_ink`. Battery saver is read from `/run/kite/power`.

**Asked over Wayfire's IPC socket** (`kite-wf call METHOD JSON`):

| Method | |
|---|---|
| `kite-mobile/launch` `{"app_id", "icon": {x, y, width, height}, "title", "image": name or file, "colour": "#rrggbb"}` | an icon was tapped. The plain page grows out of it at once; the answer's `running` says whether the program must be started. Its first window with that app id fades in |
| `kite-mobile/launch-cancel` `{"app_id"}` | it could not be started |
| `kite-mobile/icons` `{"icons": {app_id: {x, y, width, height}}}` | which icons Home shows now, and where: an app closes into its own. Send it on every change of page, empty when none is in sight |
| `kite-mobile/chips` `{"chips": {app_id: "Paused"}}` | the word at the right above a card |
| `kite-mobile/keep` `{"app_id", "title", "image", "words"}` | **before** an app is ended to save memory: it stays in Task view as its last picture, darker, with those words. `"remove": true` takes it away. Ten at most |
| `kite-mobile/home`, `task-view`, `back` | as the gestures |
| `kite-mobile/open`, `close` `{"task"}` or `{"app_id"}` | |
| `kite-mobile/zoom` `{"mode": "fit" or "actual"}` | a window made smaller |
| `kite-mobile/state` | as the event below |
| `kite-mobile/frames` `{"clear": true}` | how evenly the last 64 movements ran: frames, late ones, the slowest, the compositor's own milliseconds; `rehearsal`: what the first use of the drawing programs took, and whether it was under the sign-in's picture |

**Heard by who called `kite-mobile/watch`**, each `{"event": "mobile", "what": ...}`:

| `what` | |
|---|---|
| `state` | `base` home, app or tasks; `app_id`, `task` in front; `panel` start, shade_left, shade_right or empty; `keyboard`, `keyboard_button` (an X11 program is in front, whose text fields nobody hears of: the gesture bar shows the button that opens the keyboard), `fullscreen`, `fitted`, `zoom`, `actual`; `tasks`: `task`, `app_id`, `title`, `view`, `starting`, `kept`, the latest first |
| `tick` | a gesture passed its point of no return: the haptic |
| `closing` | a card was thrown away: wake the app if it is paused, it is being asked to close |
| `kept-open`, `kept-closed` | the card of an app that was ended was tapped (start it: the page is there already), or thrown away |
| `launch-failed` | no window after 15 s |

**Task view's measures** (360 x 740): sides 16, columns 158 + 12 + 158, cards of 24 radius under a name row of 32, from 92 to 120 above the
bottom; one app alone in the middle and larger. The app in front is at the right, the one before it at its left, older ones below.
Up closes a card; with more than four apps up and down scrolls, and sideways closes. A touch beside the cards is Home.

**An app that nobody touched an icon for** (a call, a link in another app, a notification) comes up from the foot as Start does, as wide as the screen; what is there gets darker behind it.

**The first movement.** A graphics driver makes the chip's code for a drawing program when it is first drawn with, once for each way it is used. That was half a second in the virtual machine, in which the
compositor heard no finger. `rehearsal_t` uses each once: under kite-cover's picture of the sign-in, in a corner of the real screen, one a frame, and into a picture of its own; the first name over a card (fonts, icons) as
well. 13 ms in all on an Intel chip, 1.9 s with software drawing. Mesa keeps the code in `~/.cache/mesa_shader_cache` (Panfrost too: `pan_disk_cache.c` of 25.0.7, read), so after a restart it is 0.5 s there; the sign-in's
own compositor keeps it in greetd's home. It is made again only after an update of Mesa.

**Lock and rotation** are KiteOS's own plug-ins, as on the laptop: `kite-cover/hold` before locking and unlocking and `kite-cover/release {"fade":
200}` after; `kite-rotate/prepare` 60 ms before turning (`[kite-rotate] duration = 250`). When the screen turns everything that moves is at its end,
and windows get their new size; the old picture stands until all of them have drawn themselves in it, 0.6 s at most, and turns away over the new one.

**Dragging out of Start:** a touch the shell gives away with `follow_finger` cannot come back. For a drag between surfaces use Wayland's own
drag and drop.

## What an app cannot do
| | |
|---|---|
| Lie over the shell, copy the screen, read the clipboard from behind, type for others, be the keyboard, lock the phone | A program in a sandbox (Flatpak) is not shown those protocols (KiteOS's Wayfire, `patches/wayfire/22`: a display has one filter, X11 programs' scaling needs it too). One that was installed as a package runs with all of the person's rights and could change the shell's files as well: there is no wall there |
| A pop-up over others | Only the app in front and in use, and the shell; it goes when a shade, a question or another app comes. X11 programs' menus are hidden, not closed: Wayfire would end the program |
| Have a question answered unseen | With a sheet up a touch is for that sheet or what lies over it, never for what is under it |
| Take the letters from who is typing | A window of another app that comes within a second of the last key waits in Task view. Calls and alarms are services, and come |
| Stay after it was put away, unseen, in the way of a finger | A dialog that has not closed after 1.5 s stands there again |
| Fill the memory, or stop the phone | A least width counts up to 3,000, a copy has at most 1.5 screens of pixels, Back is remembered 64 deep, five closed windows at most are still seen going; an app's name is never taken for a file |

**Without shaders** (a graphics driver that refuses them, or `KITE_MOTION_PLAIN=1` in the session) nothing is drawn by the plug-in: windows, shades and sheets
are there at once, every gesture works, and Task view is Home. Before, no gesture did anything then, and there was no way out of an app.

## What it costs
- Still: no frame, no timer. A wait with an end (an app that starts, an answer) has one timer.
- Moving: one frame a refresh. At most 1.4 times the screen's pixels are painted (Home, a card, its shadow and corners), blending only at
  borders and in fades. No texture is copied for an app of one surface; one of several (a browser's video) once per change.
- Memory: the stage's own 0.02 MB blur; one full picture for Home when it has two surfaces (9.6 MB); a page below 9.6, two more 2.4 each; an ended
  app's card 1.1. Of the apps that are away the two used last keep their pages, the next four one at half its size, the others none.

## Proof
`.github/workflows/motion.yml`: Debian 13's Wayfire with a screen of 1080 x 2220 at scale 3, drawn by the processor. A test plug-in
(`tests/film/kite-film.cpp`) is finger, clock and camera: time goes on by exactly one refresh for each frame, so a film is the same every time.
`scenes.py` films each movement and checks by number:
- a held card, shade, Start, keyboard and page follow the finger to within a pixel, and a second finger's grab in flight does not jump;
- let go, the step from frame to frame never changes abruptly;
- the last frame equals, pixel for pixel, what Wayfire shows without the stage;
- where nothing would be, magenta is painted: no frame has any;
- touches: a tap or scroll in a strip reaches the app, a gesture cancels it, what a gesture takes the app never acts on.

`hostile` plays fingers, windows, dialogs, pages and requests in random order and expects a phone that works at the end; a second job runs it with
the address sanitiser, where a use of freed memory stops the test, a third plays the main scenes on KiteOS's own Wayfire (`patches/wayfire`), which
the phone runs. The contact sheets (`films`) are to be **looked at**.

`tests/mobile/together/first.py` (`--first`) holds the first movements against the same ones a moment later, `turns.py` (`--turns`) follows two bands through a turn, `deaf.py` (`--deaf`) is a listener that does not read,
`lock_busy.py` (`--lock-busy`) stops the compositor while the phone is to lock: `tools/local run OUT ...`, and all four in the workflow **Shell and motion**.

**On a chip, with the real programs:** `tools/local run OUT --fluid [GROUP...] [dark 1.3 1.6 saver reduced]` films the shell, the kit, KiteOS's apps, the lock,
calls, hurried hands and ten apps on the laptop (`tests/mobile/fluid`): a contact sheet for each movement and, for each frame, the compositor's work, what was
repainted and how many screens' worth programs had copied to the chip. That last number is the same everywhere and has limits (`LIMITS` in `ways.py`).

**Only the phone can tell:** whether a frame is ready in 16.6 ms on the Mali-G71 (`kite-mobile/frames`), how the springs feel under a real finger,
whether the strips are too wide or narrow at this screen's edges, touch latency, and whether Panfrost takes the shaders.
