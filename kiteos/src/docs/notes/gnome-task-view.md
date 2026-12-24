# Task view like GNOME's overview: what GNOME does, and what KiteOS does with it

Owner, 2026-12-22: "please do research how gnome task viewer look and behave,
please implement the same to our task viewer".

**Changed on 2026-12-23:** the desktops are no longer dynamic. The owner used it for a day and wants them as before: "for task viewer I want
the workspace thumnail behave like before, it always show, dont automatically remove empty, can add new workspace even the previous is
empty. can give workspace name". Section 3 says how it is now; the rest of GNOME's overview stays.

Written before the code. The first part is what GNOME Shell does (release 50.0,
checked against 48.0; the overview's numbers have been the same since 48). The
second part is what KiteOS takes from it, and where it differs and why.

**Licence.** GNOME Shell is GPL. Its source, its help pages and its release
notes were read for behaviour and numbers only, by a helper who wrote down
facts; KiteOS's code was written from this note, not from GNOME's files. None
of its code is here and nothing was drawn from its artwork.

Sources: `gitlab.gnome.org/GNOME/gnome-shell` tag 50.0 (`js/ui/overview*.js`,
`workspace*.js`, `windowPreview.js`, `swipeTracker.js`, `windowManager.js`,
`searchController.js`, `dash.js` and the shell's style sheets),
`GNOME/mutter` tag 50.0 (default easing), help.gnome.org (workspaces, windows,
keyboard shortcuts, touchpad and touchscreen gestures), release.gnome.org 40 to
51. Sizes are logical pixels. Examples marked "worked out" come from the rules,
not from a measured screenshot.

## 1. What GNOME does

### The picture

Top to bottom: the panel (stays, turns clear), the search field, the desktop
thumbnails (when there are enough desktops), the desktops as cards, the dash.
With H the height under the panel and s = 2 % of H:

- the current desktop is one rounded card with its wallpaper, in the shape of
  the work area, centred. It gets what the search field, the thumbnails (at
  most 5 % of H) and the dash (at most 16 % of H) leave: worked out, 81 % of the
  screen at 1920 x 1080 without thumbnails, 75 % with, 74 % and 68 % at
  1366 x 768;
- the neighbours peek in at both sides at 94 % of its size, not dimmed. The gap
  is what fits between 24 and 80 px, nearly always 24;
- the card's corners are 30 px; its shadow is 4 px down, 16 px of blur, black at
  20 %; the backdrop is one flat dark grey, #222226, in light mode too.

### The windows on the card

- Every window but those kept out of the taskbar; minimised ones too (they
  fade in). A dialog travels with its window as one picture.
- Each window counts for more the smaller it is: 1.5 - 0.5 x (its height / the
  screen's), so small windows stay readable.
- Windows are sorted by the height of their centres and poured into rows
  towards an even row width, then each row is sorted left to right, so every
  window travels as little as possible. One row, two rows, three are tried
  until the pictures stop getting larger (how much of the card is filled counts
  a tenth as much).
- Never enlarged: 95 % of the real size at most. About 32 px between pictures.
  A single row is centred; with several rows the pictures stand on their row's
  foot.
- After a window closes nothing moves until the pointer has been still for
  750 ms, so several can be closed one after another in place; then the others
  settle in 200 ms.

### One window's picture

- The app's icon, 64 px, on the bottom edge (70 % above, 30 % below), always
  there; it grows from nothing as the overview opens.
- Title and close button only under the pointer or with the keyboard's focus:
  the title a pill 25 px below the picture, no wider than it; the close button
  a circle centred on the top corner. The picture grows 5 px on every side.
  200 ms; gone 750 ms after the pointer has left. No ring for the keyboard.

### Desktops

- Dynamic: always exactly one empty desktop at the end, two at least. An empty
  one in between goes as soon as it is not the one on screen.
- Thumbnails from the third desktop on (two in use and the empty one): a row
  between search field and cards, the current one framed with 3 px of the
  accent, the frame following the slide. A click goes there and the overview
  stays; a click on the current one closes it.
- Dragging a window: its picture shrinks to 256 px around the pointer and turns
  see-through; the others stay put. Dropped on a neighbour at the side or on a
  thumbnail it goes there; between two thumbnails a new desktop opens for it.
  The drag does not switch desktops by hovering. A drop that means nothing
  brings it back in 250 ms.

### Search, keyboard, pointer

- Typing searches at once; the cards make way for the results. Escape clears
  the search, then closes.
- Tab goes round the windows, the arrows to the nearest one that way, Enter
  opens; Page Up/Down and Home/End change the desktop. Nothing closes a window
  from the keyboard.
- A click on a window opens it, on empty card space closes the overview, on a
  neighbour goes there and stays; beside the cards nothing happens. One notch of
  the wheel is one desktop (150 ms apart at least); two fingers on the touchpad
  scroll through the desktops.

### Gestures

- Three fingers up and down: the overview follows the fingers, 300 units of
  travel from shut to open. Sideways: the desktops follow, 400 units each. The
  direction is settled after 16 units.
- On the lift: slower than 0.6 units/ms (over the last 150 ms) it goes to the
  nearer end; faster, it carries on the way the fingers went. 100 to 400 ms,
  ease-out-cubic, starting at the fingers' speed.

### Several screens

The other screens show their own windows on one card at 80 % of their height,
without search or thumbnails.

### Motion

| What | ms | Curve |
|---|---|---|
| open | 250 | ease-out-sine |
| close | 250 | ease-out-quad |
| another desktop | 250 | ease-out-cubic |
| windows settle after one closed | 200 | ease-out-quad |
| hover, title, close button | 200 | ease-out-quad |
| a new window appears | 250 | ease-out-cubic, from nothing |
| thumbnails come and go | 250 | ease-out-quad |
| drag shrinks, or comes back | 250 | ease-out-quad |

Opening really is one movement: the first frame is the desktop exactly as it
was; the card shrinks from the whole screen, each window goes in a straight
line from its real place to its place on the card, corners and icons grow, and
the neighbours come in from the sides because the card gets narrower. Search
field, thumbnails and dash do not move or fade: the shrinking card uncovers
them. With animations off everything is instant.

## 2. What KiteOS had

Task view was Wayfire's `scale` with KiteOS's labels over it: the windows
spread over the whole, unmoved wallpaper (desktop icons still showing), titles
always on, a strip of desktops at the bottom with "New desktop", and a slide
between desktops. It could not follow the fingers, show the desktop as a card,
or show its neighbours: `scale` moves the real windows with transformers and
knows one desktop at a time.

## 3. What KiteOS does now

A plug-in of its own, `kite-overview` (compositor/kite-wayfire), draws the whole
thing in the compositor in place of `scale`: one opaque picture per screen
between the windows and the taskbar. The real windows stay where they are
underneath, so the first and the last frame are the desktop itself. The shell
(kiteshell/taskview.py) keeps the search field, the keyboard and the desktops'
names.

### The same as GNOME

- The card, its neighbours at the sides (94 %, at least 24 px apart), the row
  layout with its size rule and its 95 % limit, icons on the pictures, title and
  close button on hover, the 5 px growth, the 750 ms rules, dropping on a
  neighbour, on a thumbnail or between two, the keys, wheel, touchpad and
  gesture numbers, and the table of timings above (but for the thumbnails, which do not come and go).
- The entry points are KiteOS's: Super+W (the owner's Task view key), the
  taskbar's button, three fingers up, a finger up from the screen's edge. The
  Windows key opens Start, as before.

### KiteOS's own

| | GNOME | KiteOS | Why |
|---|---|---|---|
| Colours | flat #222226 always | the window colour, a step darker, light or dark with the mode, tinted by the accent in light mode as the title bars are | it belongs to the taskbar, which stays below it |
| Dash | at the bottom | the taskbar (or the tablet's dock) | KiteOS has one already; a press on it closes Task view first, as before |
| Card size | what is left | at most 80 % of the work area's height | the taskbar is outside the work area, so what is left would be 90 % and the neighbours would be slivers. At 80 % the thumbnails also fit without the card changing size |
| Corners | 30 px | 24 px | KiteOS's largest radius is smaller than GNOME's; 30 px next to its 8 and 12 looked like another desktop's |
| Thumbnails | 5 % of the height, windows where they are, grey | 8 %, the wallpaper, windows laid out as on the card | the owner kept "desktop pictures in Task view's layout" (2026-12-02), drags windows onto them, and uses a finger |
| Keyboard | no ring | the accent ring as well | the owner's rule: a clear focus ring |
| Close from the keyboard | none | Delete, Ctrl+W, and a middle click | had it already |
| Finger | long press shows the close button | every window shows it while a finger is in use; touch and hold grabs, with the flash | owner, 2026-12-13 and 2026-12-07 |
| Beside the cards | nothing | closes Task view | owner: "Task view closes on a click on empty space" |
| Search | apps, files, windows | windows, on every desktop; Enter with no match hands the words to Start | Start is KiteOS's search |
| Desktops | dynamic, one empty at the end | the user's: "New desktop" adds one, the X on a thumbnail removes one, an empty one stays; kept over a sign-out | owner, 2026-12-23 |
| When the thumbnails show | from the third desktop on | always | owner, 2026-12-23 |
| A click on a thumbnail | goes there, the overview stays | goes there and closes | owner, 2026-12-23: "behave like before" (as Windows 11) |
| Desktop names | none | under every thumbnail; a click on the name, a right click, a hold or F2 renames | had them already |
| Other screens | their own windows only | their own cards, sliding in step | KiteOS changes desktop on every screen together |
| Search field | uncovered by the card | fades in over the second half of the opening | it is a surface of the shell's above the picture |
| Reduce motion | instant | a 100 ms fade, nothing moves | as KiteOS's other parts |
