# How KiteOS feels on a phone

The owner, 25 December 2026: not KiteOS's shell and apps as they are, but a shell made for the phone and every KiteOS
app adapted to it, as designed (`docs/design`), with good UX and good animation. This page is the rule for all of it.

## Where things live
- `kiteos/src` is KiteOS 2026.12.22, imported with git subtree. It is ours to change here; kite-os itself is not touched.
- New phone code goes into **new files and packages** (`kiteos/src/packages/kite-mobile`: shell, phone apps, the phone
  half of kiteui). Existing apps are changed **in place, in small steps, behind `kitemobile.active()`**: on a laptop they
  must look and work as before, and a later KiteOS release must still merge.
- One look: KiteOS's own colours, accent, icons, Inter. No second design language.

## KiteOS's look
The owner, 25 December 2026: "don't forget about KiteOS's look and feel". Somebody who knows KiteOS from the laptop must see at
a glance that this is KiteOS, and with the logo covered nobody should take it for Android or an iPhone. What makes it so:

- **Mica: the wallpaper is in every window.** Behind the title of each page lies the wallpaper, frosted, under KiteOS's tint
  (`#f3f3f3` at about 78 % in light, `#202020` at about 76 % in dark: thinner than drawn, because Silk hardly showed), from the top edge through the status bar to the bottom of the title and
  its chips, fading into the page. It stays in place while the page scrolls under the title; the soft edge appears only then. Use KiteOS's own picture
  (`kiteshell/mica.py`, made once and kept), never a live blur. A page with a plain grey top is not finished.
- **Glass for what floats:** Home's icon tiles, dock, shades, Start, tab pill, sheets, volume panel, lock card: the frosted wallpaper
  under a light tint (62 to 92 % by what must be readable on it), a thin bright edge (white at 75 % in light, 14 % in dark) and one
  soft shadow. The drawings have the value for each.
- **The accent comes from the wallpaper** (`kite-accent`): one main button, chosen tab, switch, slider, badge edge. Never a fixed blue.
  All else is KiteOS's neutral scale and its colour names from `kite-palette.css`; no new colours.
- **KiteOS's icons:** the coloured app, folder and file icons (Petal) large and on glass; Fluent symbols for everything small. No
  others, no letters as icons except for people without a picture.
- **Shapes:** by the table under "Balance". Cards have a hairline,
  not a shadow. Text fields show the focus as in KiteOS: the bottom edge in the accent, following the round corners.
- **Type:** Inter as on the laptop; titles bold, the rest regular and medium.
- **The same words, signs and places** as on the laptop for the same thing: names of settings, states of Wi-Fi and battery, Start's
  coloured dots, Task view, the tiles in Quick settings.
- **The same calm:** much room, few lines, one accent on a page; dark mode as good as light, wallpapers "Silk" behind both.

The test: put the picture beside the drawing in `design/screens` and a window from the laptop. Whoever builds a screen does this
before handing it over, with the default wallpaper and with a dark, a bright and a busy one: words stay readable on all.

## The screen
- 1080 x 2220 at scale 3: **360 x 740 logical**, always whole-number scale (sharp, and the least work for GTK). The design
  is drawn at 390 x 844: keep its sizes, take the difference out of gaps and list length. Everything must work from
  360 x 640 to 430 x 932, and in landscape without anything out of reach.
- System areas: status bar 36 at the top, gesture bar 24 at the bottom. Content scrolls under both; controls never sit there.
- With the keyboard up the focused field and the main action stay visible.

## Spacing: one grid, both sides equal
The owner, 25 December 2026: "put attention on padding and margin, I want it looks right and symmetrical". The first pictures had
left edges at 12, 16, 18 and 20 on one page. From now on:

- **Grid of 4.** Every distance is 4, 8, 12, 16, 24, 32 or 48. Nothing in between, no number of its own in an app: the kit has names
  for them, and apps use those.
- **One margin: 16 on the left and 16 on the right**, for everything: page title, section names, cards, fields, chips (the first
  one; the row may run out on the right), main button, round button, snackbar, tab pill's smallest distance. Glass that spans the
  screen (sheets, shades) goes to both edges and has 16 inside.
- **Inside a card: 16 left and right.** Icon 24, then 16, then the words; the words of all rows of a card start on one line, also
  under rows without an icon if others have one. What stands at the right end (value, arrow, switch) ends 16 from the card's edge.
  Lines between rows start where the words start and end at the card's edge.
- **Top and bottom equal:** what is in a row, button, chip, pill or tile is centred by what the eye sees (cap height and symbol, not the
  font's box). Two-line rows: the same room above the first and below the second line.
- **Symbols end on the margin:** an icon button is 48 wide to touch, but its drawn symbol lines up with the 16 margin, left
  (Back) and right (menu). Pairs of symbols have the same size and weight.
- **Down the page:** title to first content 16, section name to its card 8, card to next section name 24, card to card 12, last
  content to the bottom pill 24 and scrolled clear of it.
- **Side by side:** columns have equal widths and equal gaps (tiles 12, keys 6). A row of buttons is centred as a group; two buttons
  share the width evenly. Grids (Home, Start, Quick settings, Calculator, dial) have the same margin left, right and between.
- **Truly centred** means measured on the screen, not between neighbours: tab pill, sheet grabber, dialog, empty state, clock.
- **Corners fit into each other:** inner radius = outer radius minus the distance between them.
- **Large text** may make things taller, never uneven; right-to-left languages mirror the whole page.

**Glass bars that hold icons** (dock, tab pill, tool bars, media bar). The owner on the first dock: "not balanced, inner padding too
thin". The room inside is the same on all four sides and never under 12; between icons there is more room than at the ends:
- **Dock at 360 wide:** 328 wide (margins 16), 72 high, radius 24, **16 inside on every side**. Five icons of 40, 24 between them:
  16 + 5 x 40 + 4 x 24 + 16 = 328. No dividing line: Start is one of the five. Touch areas 64 x 72, side by side without a gap.
  On another width only the gaps change, all by the same amount. With four or three icons the group is centred with the same gaps.
- **Icons look equally large:** a narrow one (Phone) and a wide one (Messages) are scaled to the same visual area in their box of 40 and
  centred by their weight, not by their outline.
- **A badge** sits on the icon's upper right corner, inside the glass, at least 4 from its edge, and moves nothing.
- **Tab pill:** 12 at least beside the words of the chosen tab, 4 from its highlight to the edge all round, equal gaps. Four names that need
  more take the page's whole width, then smaller words (14, 13, 12): none is cut at normal text size. Large text lets them grow
  to 130 % as long as all stay whole.
- Page dots stand in the middle between the last labels and the dock: 16 above, 16 below. Dock to gesture bar 12.

**Measured, not guessed:** the harness reads every widget's place and fails when a left or right edge is off the margin or two sides
differ by more than 1, when rows of a card do not start on one line, when gaps in a grid differ, or when something meant to be
centred is not. After that a person looks, because the eye sees what numbers miss.

## Balance: few sizes that belong together
The owner, 25 December 2026: "make the screen more balanced, like font, padding, round". Each of these is a short family; an app
picks from it and never adds to it. The kit owns the values.

**Words** (Inter; three weights only: 400, 500, 650)
| Use | Size | Weight | Line height |
|---|---|---|---|
| Page title, large / small when scrolled | 28 / 18 | 650 | 34 / 24 |
| Big number (clock, timer, amount, call time) | 56 | 400, figures of equal width | 64 |
| Card or sheet title | 18 | 650 | 24 |
| Row, field, message, button | 16 (button 500) | 400 | 22 |
| Value at the right, tab, chip | 14 (tab and chip 500) | 400 | 20 |
| Section name, second line, hint | 13 (section 500) | 400 | 18 |
| Smallest (badge, axis of a chart) | 12 | 500 | 16 |
At most four sizes on one page. Grey for what is secondary instead of making it smaller still. No capitals for emphasis.

**Round**
| Radius | For |
|---|---|
| 8 | pictures and tiles inside a card, menus' chosen row |
| 12 | cards, fields, search, snackbar |
| 16 | glass tiles on Home and in Quick settings, large pictures |
| 24 | sheets, shades, dialogs, Task view's cards |
| half the height | buttons, chips, tabs, switches, badges |
Things of one kind on a page have one roundness. What lies inside something round is less round by the distance (24 outside with 16
between gives 8 inside).

**Heights:** 48 field, chip's touch area, small button; 56 row, main button, tab pill; 64 row with two lines; 72 row with a picture. Nothing in
between.
**Symbols:** 20 in chips and fields, 24 in rows and buttons, 32 app icons in lists, 40 people, 48 app icons on tiles of 64. Line
weight as thick as the words beside them.

**Weight on the page**
- One thing leads: the title or the big number. One filled button in the accent at most; all other buttons are quiet.
- Around a group there is more room than inside it: 24 outside, 16 in the card, 8 between what belongs together.
- Heavy things rest at the bottom or in the middle, not in one corner. A lone round button is balanced by the tab pill in the
  centre; without tabs the main action is a wide button, not a round one.
- A page with little on it sits a third from the top, not glued under the title; a full page breathes by its groups, not by smaller
  words.
- Light and dark have the same balance: dark mode uses weight 400 where light does and thinner glass edges, or it looks bolder.
- **Squint test:** blurred until words cannot be read, the page still shows its order: title, groups, the one action. The harness puts such a
  blurred small copy beside each picture.

## Touch and layout
- **Targets.** This screen has 17.4 pixels per millimetre: 48 units are 8.3 mm, 56 are 9.7, 69 are 12. People need 9 to 10 mm for
  sure hits with a thumb, less in the middle, about 12 in the corners [2][3][5]. So: nothing under **48 x 48**; what is used often or
  in a row (main button, list row, dial and keypad, call buttons) **56 or more**; what sits in a corner or at the edge has a touch
  area of **64**, though it may look smaller. At least 12 (2 mm) between neighbours that do different things. Nothing that
  destroys is next to what is used often.
- **What the page is about sits in the middle**, where people look and touch first [5]; tabs, search and the main action along
  the bottom, rare things at the top. Never the only way to something important in a top corner.
- **Show the ways, do not hide them:** up to five places are a visible tab pill. No menu button that hides them: on phones people
  used hidden navigation in 57 % of cases against 86 % with some of it in sight [7]. More places (Settings) are a list page.
- Tabs are a floating pill at the bottom, truly centred; lone round buttons sit 16 from the edge and never push it off
  centre.
- One column. A list and its detail are two pages, never two panes. Hover does not exist: whatever a tooltip or a
  right click did on the laptop has a visible way or a long press here.
- Type: sizes by the table under "Balance", nothing under 12. Contrast 4.5:1, also over wallpapers. Large text (130 %, 160 %) wraps or shortens with an ellipsis, never overlaps.
- Menus and short choices come up from the bottom as **sheets**: grabber, title, a visible Close, rows of 56; drag down, Back or
  a tap outside closes too. A grabber alone is overlooked [1]. Never a sheet on a sheet, never a long form or several steps in
  one: that is a page.
- Undo instead of "are you sure" wherever undoing is possible.
- Every page has its empty, loading, offline and failed state, in plain words with one next step.
- Everything has an accessible name; the order of focus follows the page.

## Keyboard
The owner, 25 December 2026: it opens by itself on text input. The base is KiteOS's own `kite-osk`, which already follows the
focus of text fields through the compositor.
- **Tapping a text field opens it, every time, in every app**: KiteOS's, the browser's pages, Terminal, Flatpaks, Qt and X11 programs,
  password questions, the lock screen, first start. Tapping a field that already has the focus, with the keyboard closed,
  opens it again. An app where it cannot work gets a keyboard button on the gesture bar instead of nothing.
- **Not by itself without a tap**, except on a page whose one purpose is typing (search, a new message, a PIN or password): then it
  is there as the page arrives. A page that merely puts the focus somewhere does not make it jump up; coming back to an app
  shows it again if it was up when the app was left.
- **It goes** with Back (first Back closes only the keyboard), with a drag down on it, on Send or Done where that ends the typing, and
  when no text field has the focus any more. Moving from field to field never makes it close and open.
- **The right keys for the field:** numbers for numbers, a dial for telephone numbers, `@` and `.` for mail, `/` and `.com` for
  addresses, a PIN pad for PINs; Enter says what it does (Next, Search, Go, Send, Done). Passwords: no suggestions, nothing is
  remembered, the letter shows for a moment.
- **Nothing is covered:** the page makes room in the same movement, the field with the cursor and the main action stay in sight,
  long text scrolls to the cursor.
- It appears within 100 ms and moves with the page as one, by the compositor. It stays ready in memory; closed, it costs no wake-ups.
- A connected Bluetooth or USB keyboard keeps it closed; a button brings it up all the same.
- Keys: at 360 wide a key is 6 mm across, less than a thumb needs, so touches are matched to the likeliest key, a second finger
  completes the first key [8], and the pressed key shows above the finger.

## Gestures (the compositor owns the edges)
| Gesture | Does |
|---|---|
| up from the bottom | Home; from Home: Start (all apps) |
| up from the bottom, slowing down on the way | Task view: as soon as the finger is slow past a quarter of the screen. No waiting for a timer [8] |
| left or right along the bottom | the app before or after |
| in from the left or right edge | Back: closes the topmost sheet, page, then app; the bubble shows it |
| down from the top, left half / right half | notifications / Quick settings |
| long press on Home | edit Home |
- **Back shows where it leads** before it is done [6]: the page follows the finger, shrinks to 90 % at most, moves 10 at most
  with a decelerating curve and stays 8 from the edge; the page or Home behind it is visible from the start, never an empty
  moment between. Letting go early puts it back.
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
| Release of a gesture, app to Home, Home to app | spring, damping 0.86, response 0.34 s, takes over the finger's speed |
| Sheets, shades, Start | spring, damping 1.0 (no overshoot), response 0.30 s |
| Page forward / back | 240 ms in, new page from the right by 30 % with a fade; back 200 ms. Leaving is always quicker than arriving [4] |
| App opens | grows out of its icon; a plain page in the app's colour with its icon shows **at once**, and the app's first frame fades in over 120 ms |
| App that comes by itself (a call, a link) | up from the foot like Start, the whole width; the app before gets darker behind it |
| App closes to Home | shrinks into its icon if that is on the page, else to the middle and fades |
| Small states (switch, chip) | 150 ms, `cubic-bezier(.2,0,0,1)` |
| Press | feedback within one frame: 97 % size or a tint; release 180 ms |
| List: item added, removed | 200 ms, neighbours close the gap |
| Lock | the card fades up 200 ms; wrong PIN: three shakes of 8 px, 300 ms, with a haptic |
| Rotation | one cross-fade with a turn, 250 ms |
- **Reduced motion** (Settings, Accessibility): every movement becomes a 120 ms fade. **Battery saver**: no blur and no
  parallax; times stay the same, so the phone feels the same.
- Nothing takes longer than 400 ms, and what happens often is shorter and smaller than what happens seldom [4]. Nothing moves at
  constant speed.
- **Haptics** through feedbackd: a light tick of 10 to 20 ms at a gesture's point of no return, on switches and long press; stronger
  for a wrong PIN and calls; none for plain taps. The same event always feels the same. If this phone's motor can only buzz,
  touches get none at all: none is better than a buzz [9].
- Something visible answers within 100 ms; over 1 s shows that it works; over 10 s shows how far it is and can be stopped [10].

## Proof
Every screen has a test in CI that opens it at 360 x 740 (light, dark, 160 % text, keyboard up where there is a field) and keeps the
picture; somebody **looks** at each. Motion is filmed frame by frame in the headless compositor and checked by numbers: follows
the finger, no jump at release, no frame that shows neither the old nor the new. Speed on the real chip is only
measured on the phone, and is not claimed before.

## Sources
Read on 25 December 2026. The numbers above follow them where they agree and say so where a choice was made.
1. Bottom sheets: <https://www.nngroup.com/articles/bottom-sheet/>
2. Touch targets, 1 cm and 2 mm apart: <https://www.nngroup.com/articles/touch-target-size/>
3. Parhi, Karlson, Bederson 2006, 9.2 and 9.6 mm for one thumb: <https://dx.doi.org/10.1145/1152215.1152260> (abstract only)
4. Animation, 100 to 400 ms, exits shorter: <https://www.nngroup.com/articles/animation-duration/>
5. Hoober, where people look and touch, 7 mm in the middle to 12 in corners:
   <https://www.uxmatters.com/mt/archives/2017/03/design-for-fingers-touch-and-people-part-1.php>
6. Predictive back: <https://developer.android.com/design/ui/mobile/guides/patterns/predictive-back>; edge to edge and insets:
   <https://developer.android.com/design/ui/mobile/guides/layout-and-content/edge-to-edge>
7. Hidden and visible navigation (websites, 2016): <https://www.nngroup.com/articles/hamburger-menus/>
8. GNOME Shell on mobile, against "swipe, stop and wait": <https://blogs.gnome.org/shell-dev/2022/09/09/gnome-shell-on-mobile-an-update>
9. Haptics: <https://developer.android.com/develop/ui/views/haptics/haptics-principles>
10. Response times: <https://www.nngroup.com/articles/response-times-3-important-limits/>

Springs: Material 3's tokens (androidx, `StandardMotionTokens`, `ExpressiveMotionTokens`) have damping 0.9 or 0.8 and stiffness 1400 to 200,
that is a response (2 pi / root of the stiffness) of 0.17 to 0.44 s for things that move, and damping 1 for fades. Ours lie in that range.
Plasma Mobile moved its gestures and task switcher into its compositor for speed (search summary; the page itself did not load).
