# Who moves what: the contract between apps, the shell and the compositor

GTK draws with the processor. So an app draws a page or a sheet **once**, and the compositor moves it as a picture. This page
is the agreement between the two sides:

| Side | Code | Track |
|---|---|---|
| Apps and the shell | `kiteos/src/packages/kite-mobile`, `kitemobile/motion.py` | `wip/mobile-kit` |
| Compositor | plug-in `kite-mobile-motion` | `wip/mobile-motion` |
| The words between them | `kiteos/src/compositor/protocols/kite-motion-v1.xml` (normative; this page explains it) | both |

Times, springs and gestures are in [PHONE-UX.md](PHONE-UX.md); they are the compositor's to apply, no client sends any.

## Why a Wayland protocol and not Wayfire's IPC socket
A request in the protocol belongs to one surface and is **in order with that surface's frames**: "the next frame is the
new page" is exact. Over the socket it would race with the frame, the app would have to name its window (several apps can
live in one process), and an app that dies would leave state behind. The client side needs no new library: libwayland
through ctypes, on GTK's own connection, as KiteOS's keyboard and power daemon already do.

A client looks for the global `kite_motion_manager_v1`. **Is it missing, everything still works** (see Fallback).

## What the compositor does without being asked
| Surface | Is treated as |
|---|---|
| a toplevel without a parent | an app: full screen, no frame, under the status bar and the gesture bar |
| a toplevel **with a parent** (any dialog) | a sheet: as wide as the screen, at its natural height but at most the screen less 56, at the bottom, the parent dimmed. A dialog as tall as the screen is a page |
| layer-shell surfaces | as they ask; the roles below say how they move |
| the keyboard (namespace `kite-osk`) | role keyboard |

So an unchanged GTK or Qt dialog comes up as a sheet. Never a sheet on a sheet: when a sheet opens over a sheet, the
lower one fades out in place and comes back when the upper one goes.

## Pages inside one window
All pages of an app are one surface. The app does **not** animate: it changes its page in one go.

    forward                                        client                          compositor
      a row is tapped                                build the page
                                                     page(7, push)                 nothing yet
                                                     show the page, draw, commit   keeps the picture of the old page,
                                                                                   moves the new one in (240 ms)
                                                                         page_done(7)
                                                     load what is heavy

- `page` belongs to the **next commit with a buffer**. Send it and change the page in the same turn of the main loop.
- Build the page first, then push: what is not there in the first frame pops in later. Placeholders are fine.
- Until `page_done` the client draws no more than it must. It always comes; the kit goes on after 600 ms without it.
- The compositor keeps the pictures of the pages below: the one directly below at full size, two more at half, older ones none
  (9.6 MB + 2 x 2.4 MB on this screen). They go when the window closes or changes size, and when four other apps have been used since.
- `forget_pages` when the pages below changed (a folder was emptied, light became dark): a wrong picture is worse than none.
- `replace` is for a page that changes in place (loading to loaded, a new day). **Tabs send `cut`**: a tap on a tab answers at once.

## Back
The compositor owns the edges and decides. The client only says beforehand what a Back would do, with `set_back`, each time
that changes:

| `set_back` | While the finger moves | On completion |
|---|---|---|
| `leave` | the app shrinks, Home or the app before shows behind | the app is left; **no event**. The window lives on |
| `page` | the page shrinks and follows, the kept picture of the page below shows behind | the picture of the page below fills the screen, `back(serial)` goes out |
| `quiet` | only the bubble | `back(serial)` |

- On `back` the client changes to the page below, sends `ack_back(serial)` and commits; the compositor fades from the picture
  to the real page (80 ms). The client sends no `page(pop)` for it. Without an answer in 700 ms the surface is shown as it is.
- Taken back by the finger: nothing is sent. The client never knew.
- A Back button in the app is `page(n, pop)`: the same movement, without a finger.
- **Order:** the keyboard goes first (the client is not asked), then a sheet (`dismissed(back)`), then this table.
- A second Back may come before the first is answered. The compositor sends it at once; the client may answer only the last.

### A page that glides
While a page of the kit scrolls, its content lies in up to eleven subsurfaces **under** the window, which is clear there (`kitemobile/strips.py`): a step
moves them, in the window's own frame. They are cut at the window's edges, so the window's box stays what it was. A picture taken meanwhile
(Task view, a page kept) has to take the subsurfaces with it. At rest the window is one surface again.

- **It is laid there before it moves** (`warm()`): when a finger lands on the page, three strips a time, so that the first frame of the glide only
  moves them. They stay five seconds after it. The compositor then takes the window's own picture for a card or a page, if that is opaque and hides
  them all: a gesture that begins just then copies nothing.
- **On the screen's own pixels:** the window is made of whole units of three pixels, so the part of one is cut from the strips' pictures
  (`wp_viewport`, 1/256 exact). A glide ends on a whole unit (`Fling.to_whole`): GTK keeps no other, and the page shifted as it came to rest.
- Start and the notifications glide the same way (`Surface.glides`), over the wallpaper's glass as the floor.

### Other apps
A toplevel that never made a motion object (Brave, Qt, plain GTK) gets the key `XF86Back` (evdev 158) on completion, with
the bubble only. How such an app is left: Home. **Never both** the key and the event. The kit handles that key as well, so that a
keyboard or an older compositor works.

## Sheets
- A sheet is a toplevel of its own with a parent, role `sheet`. It draws its grabber, title, Close and content, and leaves room
  for the gesture bar inside itself (`insets`). It does **not** draw the dimming, a shadow or its round top corners beyond
  leaving them transparent: corner radius 24, top only.
- Mapped = it comes in. Unmapped by the client (a row was chosen) = the compositor moves the last picture out.
- Put away by the person: the compositor sends `dismissed(reason)` as soon as it is decided and is already moving the picture;
  the client unmaps. Which ways are open: `set_dismiss`. A window that is still there after 1.5 s comes back.
- **The finger:** a drag on the sheet belongs to the client first (a list may scroll). When it is the sheet that should move, the
  client sends `follow_finger`; the compositor cancels the client's touch and counts from where the finger landed, less 8, so
  that a client that was busy loses nothing of the pull. The kit does this after 8 of movement on the grabber or title, or
  downwards in content that is at its top. When the finger has lifted before the compositor hears of it, the touch ends without a
  cancel and the client decides.
- With the keyboard up the sheet stands on the keyboard.
- **The shell's own sheets** (a folder, an app's menu, a password) are layer surfaces of their own with the role `sheet`: as large as the card, at the
  screen's foot. The compositor dims what is below, moves them, stands them on the keyboard and sends the same `dismissed`. (They were painted inside Home's
  surface: two or three frames of 50 ms each.)

## Shades, Start, Home and cards (the shell)
- Mapped once, when the shell starts, and kept: they are drawn before a finger needs them. The compositor parks them (off the
  screen, no frame callbacks) and says where they are with `visibility`. On `parked` timers stop; on `arriving` the time and
  lists are brought up to date.
- Gestures are the compositor's from the first pixel; `show` and `hide` are for taps, keys and commands.
- **Back inside a shade or Start** follows `set_back` too: `page` or `quiet` sends `back(serial)` and the surface stays, `leave` (the
  start value) puts it away with `dismissed(back)`.
- They fill the whole screen and are opaque (Mica painted by the shell): the compositor puts nothing behind them.
- `card` is for small things that come and go: grows from 92 % with a fade (180 ms, going 120 ms); the edge nearest to it stays
  where it is. Unmapping it is enough. One as large as the screen only fades. `page(replace)` before it draws something else in the same place (a call
  that is answered) fades from the one to the other.
- **A card under a finger** (a notification): `follow_finger`, and it goes with it: up is `dismissed(drag)`, to the side `dismissed(aside)`, a little is nothing.
- **Pages inside a shade** (Wi-Fi's list behind its tile): `page(push)` and `page(pop)`, as in an app.
- `task_view` is the shell's own frame around Task view (the count, Close all): the whole screen, clear where the cards are, its input
  region on its own controls only. The compositor draws the cards and their names, fades this surface with them and sends every
  touch that is not on its controls to the cards. Free for it: the top 92 less the status bar's 36, and the bottom 120.
- **Two surfaces for Home:** the wallpaper in the layer `background`, the icons (role `home`, clear behind them) in the layer
  `bottom`. Then Task view stands before the blurred wallpaper alone; with one surface the icons melt into the blur.

What the shell asks and hears apart from any surface (apps started from an icon, where the icons are, apps ended to save memory, the haptic
tick) goes over Wayfire's IPC socket: [MOTION.md](MOTION.md), "For the shell".

## Keyboard
- **Role `keyboard`: mapped once and kept, parked like the shades.** `show` when a text field wants it, `hide` when none does. It is on its
  way with the next frame. `show` while it is up does nothing: from field to field nothing moves. A keyboard without a motion
  object (namespace `kite-osk`) is shown when it maps and goes when it unmaps.
- The app in front gets **one** new size (its height less the keyboard's), sent when the keyboard starts to come up.
- Page and keyboard move as one: the last frame goes up by what the text cursor (`cursor_rectangle` of text-input-v3) needs to
  stand 16 above the keyboard, and the app's new frame fades in on the way, 120 ms. If the app says the cursor's new place before
  it commits that frame, the two pictures fit exactly. A page whose cursor is not covered does not move.
- GTK 3 tells the compositor's text input nothing of its cursor in time, so the kit says it with **`set_field(x, y, width, height)`** (version 2, all 0:
  none), in the commit in which it stands there. Both pictures of the page move by one and the same way; if the app drew the field elsewhere than was
  reckoned, the difference is made up for on the rest of the way. Start's search does the same over a list that stands still; until Start has
  answered the keyboard pushes the field's line up in front of it.
- **`set_head(height)`** (version 2): the title row down to there stays where it is, only what is below it moves.
- The client scrolls its focused field into view in that same frame.
- Going down: the larger size is asked for at once, the strip below shows the page colour until the app's frame is there; the page stands until then, and
  goes by as much as its field does in the new frame.
- It is for whoever has the keyboard's focus: with a shade, Start or a card typing, the app below keeps its size. It goes with them.
- **Put away by the person:** Back (`dismissed(back)`), or a drag: the keyboard sends `follow_finger` when a finger on it moves
  down and is not typing. It is on its way already when `dismissed` comes; it stays mapped.
- Its height may change while it is up (another layout): the compositor follows the new size.
- When it comes is the keyboard's own matter (`kitemobile/osk.py`, `keymodel.Wish`): it hears of fields from the input method and of
  taps from the plug-in `kite-keyboard` (`kite-keyboard/taps`). It needs `show`, `hide`, `follow_finger` and `dismissed`, nothing
  else (without the compositor's half it maps and unmaps). Its surface is 280 high, on a screen that lies on its side 192, the gesture bar's 24 included;
  the picture of a pressed key stays inside it.

## Insets
`insets(top, right, bottom, left)`: 36, 0, 24, 0 upright. For Start, the shades and cards `bottom` is the
keyboard's height while it is up, sent as it begins to move: they keep their size and lay themselves out above it in that frame. Surfaces fill the whole screen; content runs under both bars, controls
stay out. Without the event the kit takes those numbers for a window that is as tall as the screen, and 0 at the bottom for one
made shorter by the keyboard.

## Without the focus
While an app goes Home or stands as a card in Task view it does not have the keyboard's focus. It must not look different for it: no
paler title, no other colours in GTK's `:backdrop` state.

## Reduced motion and battery saver
The compositor reads both itself. The messages are the same, only shorter: `page_done` after 120 ms.

## Fallback: no plug-in
| | What the kit does by itself |
|---|---|
| Page | changes at once, no movement (a GTK slide of the whole screen would stutter) |
| Sheet | inside the app's window: dimming at once, the sheet slides 24 with a fade, 150 ms; drag to close follows the finger |
| Back | keys `XF86Back` and `Escape` |
| Insets, keyboard | the numbers above, from the window's size |
| Shell surfaces | plain map and unmap |

The kit chooses once, when the first window opens. `KITE_MOTION=0` forces the fallback (tests, comparisons).

## Rules for both sides
- Values are only added, at the end, with `since`. The client binds the lower of the two versions.
- The compositor never waits for a client: every wait above has a limit.
- A client may be paused (frozen) at any moment. The compositor sends it nothing that needs an answer then; a kept
  picture stands in for it until its first new frame.
- Tests: `tests/mobile/test_motion.py` runs the client against a small server in software; the motion track films the real thing.
