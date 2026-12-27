# Start, refined (owner, 25 December 2026: three pictures, "lets refine start menu", "include that in this release")

The pictures are the owner's own (1: a search for "code"; 2: a folder opened; 3: Start as it opens). They show the look and the parts; some words in them are
stand-ins. Rule for all of it: **what is shown is true and works.** What the owner said after he had seen it (next section) goes before the pictures.

## The owner's words since the pictures (25 December, evening)

| His words | What Start does |
|---|---|
| "takeout the keyboard shortcut" | No app's shortcut in All Apps, no key chip in the search box, no "Keyboard shortcut…" in the right-click menu |
| "also separate pin and recent, pinned first in tiles the 4 recent in all apps style" | **Pinned**: cards. Under it **Recent**: the four apps used last, as rows in the two columns of All Apps. Then **All Apps** |
| "also remove desktop name in bottom" | No desktop and no "+" in the foot |
| "whats with 1,2,3,4,5,6,7.... badge in pinned?" | No numbers on the cards or in a folder. They told the Alt+1 … Alt+9 of the pictures; with "takeout the keyboard shortcut" those keys went too, and the Alt+letters of a search |
| "also dont forget the notification badges still on ya" | Red counts on cards and folder cards (the icon's corner), in an open folder, and on the rows of Recent, All Apps, the phone's apps and a search |
| "why the folder not open directly below the folder tiles?" | It opens right under the line its card stands in; a second line of cards goes down under it. In All Apps right under its own row. A tip points at the card or row |
| "the bottom section icon size and font size should stay as before" | The foot as it was: picture 32 px, name at the ordinary size and weight 500, signs 16 px in buttons of 32, the same distances, 52 px high (compared with the old one pixel by pixel) |
| "make tiles and folder little bit transparent and blur" | Cards 42 % and the open folder and the best match 48 % of the light colour (72 and 86 before), the drawer's tint 78 % (85 before), so the blurred wallpaper is seen in them; a light line along their top. Dark: white at 6 and 7 % on 82 %. High contrast: solid |
| "there is no limit for pinned apps" | As many pinned apps and folders as one likes, five in a line; Recent and All Apps follow, and the whole page scrolls. (It was two lines, ten, by the first text) |
| "click on cpu and ram bring task manager" | It does, by mouse and keyboard |
| "make cpu and ram blended with container, only shows background when hover" | Plain words on the foot's band; the soft fill of the Settings and Power buttons, 32 px high, only under the pointer. Downloads, when it is switched on, the same |
| "also audit drag and drop between section, right click?" | Gone through once by the builder (below); the audit's list is docs/audit/start-audit.md |

"Enter ↵" (best match), "Esc" (search box, folder) and "Ctrl+Enter" (a command) are still written where they work: they are in his pictures, say what that very
key does there, and he saw them when he spoke. If they are meant too, they are `startkit.chip` in start.py and startresults.py.

## As it opens (picture 3)
- **Card** 580 x 600, 12 px corners, frosted (`fit_room` for the on-screen keyboard and low screens), 20 px at the sides.
- **Search field**: a rounded rectangle, 36 px high, "Search apps, files, or type >command…"; at its right `>_`, which puts ">" into it; with words in it a cross and "Esc". With the focus: accent outline and a soft ring.
- **Pinned**: white cards, five in a line, icon 42 px (the size KiteOS's icons are drawn for), name in up to two lines; no limit to their number. Empty: "Drag an app here to pin it".
- **Recent**: the four apps opened last, wherever they were opened, pinned ones too (owner, 27 December 2026; before, only what Start opened and what had no card above). Not there while there are none.
- **All Apps**: by the alphabet in two columns, letter headings, 33 px rows with a 20 px icon. An index A to Z at the right edge: a click, a drag or the arrow keys jump, letters without apps are pale; other scripts and digits
  under "#". A letter with very many apps goes on in the second column. The section's title stays at the top while the rows scroll (his wish of 8 December), now in the middle, where it covers no name.
- **Foot**: picture and name (opens Your account); **CPU and RAM** (opens Task Manager), read from /proc every 2 s only while Start is open; Settings; Power. A right click on the foot chooses: Downloads (picture 2; off at first), Processor and memory.

## A folder (picture 2)
- A folder is a card with four small icons and a chevron. Opened, it unfolds **in place, right under the line of its card**: folder sign, name with a pencil to rename (F2 too), "(8 items)", **Launch All** (from nine apps on it asks once more in the button), **Esc**;
  four in a line, pages of eight with dots and "Page 1 of 2". What was under it moves down. Down goes from the card into it, Escape back to the card.
- Folders that are not pinned ("More settings", "System") are rows under their letter and unfold under their row over both columns.

## A search (picture 1)
- **Best Match**: a card with an accent edge: icon, name, "Application • /usr/bin/kite-calc", Enter; under a line its actions: the last files opened with it (GTK's list of recent files, at most two) and the launcher's own (New Window ...).
- **Apps**: four further matches, "Show n more". **Commands & Actions**: `>name` when the search is the beginning of a program; `>kill name` while the app runs; known safe ways to start it from `start-commands.json`. **Settings**: settings apps, pages and rows of pages
  (`kite-settings PAGE ROW` opens at the row). **Matching Files**: sign by kind, name, folder, size and when it changed. The web last.
- **">" first**: a command: Enter runs it in Terminal, Ctrl+Enter without a window; programs that begin so (Tab writes the first one out) and the last commands (20, on this computer, can be cleared; one that begins with a space is not kept).

## What must stay
Opening at once (prepared and cached), 140 ms, no work while closed; badges of notifications; the phone's apps; drag to pin, to arrange and to make a folder; Edit launcher and the rest of the right-click menus; typing anywhere searches;
the tablet layout and touch; dark mode, high contrast, large text, reduce motion; screen reader names; the taskbar's "start" and "start-search" actions.
`~/.config/kite/start.json` is kept, with new keys only (`pinned`, `foot`, `commands`, `pins_made`). An older version reads its own keys from it, but leaves the new ones out when it writes: after going back and coming again,
Pinned is made as the first time, and the last commands are gone.

## Decided while building (the owner was not asked)
- **The first time** the person's own folders are pinned, then the apps that led their own arrangement, as far as the first line has room (a new account: KiteOS's favourites). (The first text said folders only; that was for a row that recent apps filled. With Recent apart, most people would have found Pinned empty.) What is unpinned later stays so.
- **Every app is in All Apps**, pinned ones too. An app in a folder stands in the folder's row; when that folder is pinned, its apps have rows of their own, so that nothing is only behind a card.
- **Terminal**: the person's own shell reads the command as an argument (aliases work, nothing is changed) and stays with a prompt. `kite-terminal --hold` did not: after an interactive shell its "Press Enter" had lost the terminal.
- **"> kill NAME"** with the name of a running app offers to end that app first, because `kill` takes only numbers. `kill 123`, `kill -9 …` run as typed. ">" alone and Enter does nothing (not the last command again).
- **Ending an app** is not offered for web apps (they run in the browser), for KiteOS's apps that share one process (kite-apphost) and for the phone's. An editor started in a terminal is not the terminal's.
- `code --diff` and "Clone Repo" of the picture are not there: the first needs two files, the second is no action of the launcher. VS Code keeps its recent folders to itself, so "Open Recent" shows only what GTK's list has.
- **Dragging**: the others make way after 120 ms over an edge, so that an app one drags past others can still be dropped onto one of them. An app dragged from its card or folder to the list below is unpinned, or leaves the folder.
- **Dragging says what it does**: over Recent or All Apps their title reads "All Apps: let go to unpin it" (or "to take it out of “…”"). An app goes into a folder's row there, onto another app's row nothing
  happens (it is by the alphabet). Held at the list's edge it scrolls, at an open folder's side its page turns. What is dragged is Start's own kind of data: no window or search box takes it in as text.
- **Quiet words in dark mode** are 82 % white (70 before): on a bright wallpaper they had 3.7 : 1.

## Measured (tests/desk, this laptop, 160 apps)
Opening 8 to 27 ms on the main loop, a letter typed 5 to 20 ms, the main loop held up at most 27 ms in a session of opening, typing, unfolding and arrow keys; scrolling 5.7 ms a frame (worst 7.6), unfolding 4.3 (worst 8.8). After an app was installed the
lists are made again while Start is closed: some 80 ms, and the first opening after that 80 ms. Closed for 6 s: no processor time at all.
With 100 pins: opening 12 to 38 ms, scrolling 3.4 ms a frame (worst 18), an app dragged from All Apps up past twenty lines of cards to the first place; the lists are measured while Start is closed (some 110 ms once, after a change).

## Tried (tests/desk, mouse and keyboard)
- **Drag and drop**, each with its result checked: card to another place and the other line, onto a card, onto a folder, into an open folder at a place, onto Recent and All Apps; a recent app to the empty rest of a line, onto a card, onto a folder; within an open folder,
  out of it to both lines and to Recent, to its next page; a folder along the cards and off them; let go over the desktop, the taskbar, the foot, the search box: nothing changes.
- **Right click and Shift+F10**: a card, a folder's card, row and head, a recent app, an app in a folder, a file, a command, the search box, the foot. Pin and unpin (Start, taskbar), Rename, Move out of folder, Remove folder, Write it in the search box and Downloads were pressed and did it.
  Escape closes the menu, Start stays, the focus is back. Nothing has a menu where there is nothing to choose: letters, A to Z, a page of Settings, the web line, `>kill`.
- Light on flower, nightfall and kites, dark on kites-dark, dunes and flower, each as it opens, with a folder and in a search: `desk check` finds no pale words. 1366x768, text 125 %, 1280x720 at 150 %, tablet layout, high contrast.
- `stress --only shell`: seeds 31, 41 (light) and 42 (dark, tablet layout, 125 %), 51 (light), 52 (dark) and 61 after the last change: no program ended, no traceback.

## Left for the audit (gone through since: start-audit.md)
- Not looked at: 1920x1080 at 125 %, 1024x600, text 150 %, folders of 40 apps, 300 apps, a damaged start.json in the running shell, Launch All and each app's own actions one by one, "Uninstall in App Centre…".
- On the device only: a finger's long press and drag, the on-screen keyboard under the search box (the rig has no touch screen that brings it up), a real indexer, the Chromebook's speed.
- `can_uninstall` opens App Centre's Installed page, not the app itself: App Centre has no option for that.

## Sizes after the release (owner, 26 December: "recent and all apps need slightly bigger icon, also little bit mor space between app in pinned folder tiles", "please refer to windows about this")
Microsoft's icon guide (learn.microsoft.com, "Construct your Windows app's icon") names 24 px for the list of all apps, search results and the taskbar. So: Recent, All Apps 24 px (20 before) in rows of 34 px and more, search results 24 (22).
A folder's card: 8 px between its four icons (4 before), the icons 18 (19); Microsoft gives no number for that. The cards' own icons stay 42, larger than Windows' 32.

## The open folder, as Windows 11 has it (owner, 26 December, after the release)
"I think we need to follow windows about expand a folder"; "since the folder not open in bottom anymore, please remove the arrow down"; "make the popup grid more square, based on the app in folder"; "also this index should follow the all apps
container"; "by default after fresh install no pinned apps and no app in folder"; "also give some more space between section". This replaces the folder unfolded under its row (22 December's pictures) and the first pins.
- `startapps.Pane` is a panel in the overlay over the lists: it grows out of its card or row (0.90 to 1 in 160 ms; with Reduce motion only a fade), the rest of Start is at 45 % and does not move. A press beside it, Esc or the same card closes it. Its glass is
  Start itself, drawn 14 times smaller when it opens and stretched; high contrast: solid. A click on the name (or F2) changes it. Launch All stayed. Gone: the pencil, "(5 items)", the Esc button and the line under the apps.
- `startdata.folder_shape()`: 2 x 1, 2 x 2, 3 x 2, 3 x 3, 4 x 3, 4 x 4, then pages (a wheel notch or a sideways slide turns one); a low screen gets fewer rows.
- Dragging: something held beside the open folder for 300 ms closes it, so that it can be dropped anywhere in Start; an app held over a folder's card for 700 ms opens it, as before.
- A to Z stands beside All Apps and scrolls with it until it is under the title; what is below the lists' edge is cut, as the list is.
- A fresh installation (and "reset the desktop"): nothing pinned, no folders, every app in All Apps; only the live stick pins "Install KiteOS". An arrangement somebody has stays as it is.
- 30 px over a section's title (19 before).

