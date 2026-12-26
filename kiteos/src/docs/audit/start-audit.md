# What the audit of the new Start must go through

Asked by the owner on 25 December 2026: "do audit in new start menu ya", then "also audit drag and drop between section, right click?". The auditor has not built it. Judge by the owner's three
pictures and "The owner's words since the pictures" in start.md, in that order of age: the newest word wins.

## Drag and drop, every way round (mouse, then a held finger)
Each: is it seen where it will land, does the panel or list scroll at its edges, what does Escape and a drop outside do (nothing may change), is it kept after closing Start and after a restart of the shell?

| From | To | Expected |
|---|---|---|
| Pinned | another place in the same row, and in the other row | arranged there; nothing else changes its order |
| Pinned | the middle of another pinned app | a new folder of the two, which opens or can be named |
| Pinned | the middle of a pinned folder; an open folder's panel | goes into it, at that place |
| Pinned | All Apps, Recent | taken off Pinned (the app stays installed), or nothing: one of the two, always the same, and seen before the drop |
| All Apps, Recent | Pinned: between two, on an app, on a folder, on the empty rest of a row | pinned there; folder; into the folder. There is no limit to pins (owner: "there is no limit for pinned apps"): with 40 of them too, and the page scrolls while something is held at its edge |
| All Apps | an open folder's panel | into it |
| All Apps | elsewhere in All Apps | nothing (it is by the alphabet) |
| an open folder | another place in it, its other pages | arranged; the page turns when held at the edge |
| an open folder | Pinned, both rows | out of the folder and pinned there; a folder with one app left, and with none, is tidy |
| an open folder | All Apps, Recent | out of the folder |
| a folder | another place in Pinned; onto another folder | moved; never a folder in a folder |
| any app | the taskbar, the desktop, a window, Start's foot and search field | as before the new Start, or nothing; no crash, no lost app |
| a search result, a file | Pinned, the desktop | as before, or nothing |

Also: an app dragged only past others (nothing moves for good), a drag while the other row is folded away under an open folder, a drag that begins on the badge, a double drag, Start closed or the app removed in the middle of a drag, 300 apps.

## Right click (and the Menu key, Shift+F10, a held finger), everywhere
On a pinned app, a pinned folder, an app in an open folder, the folder's head, an app and a folder in All Apps, a letter heading, the A to Z index, a recent app, the best match and its chips, a further match, a setting, a command, `>kill`, a file, the web line,
the foot (name, picture, CPU and RAM, Settings, Power), the empty card, the search field (cut, copy, paste). For each: the menu is there where it should be, opens beside its item and wholly on the screen, has only entries that make sense there
(Pin or Unpin, not both; "Pin to taskbar" or "Unpin from taskbar" as it is), **each entry is pressed once and does what it says**, Escape closes the menu and not Start, the keyboard comes back to the item, the item is marked while its menu is open.

## Looks and use
Beside the pictures; light, dark, high contrast; text 100, 125, 150 %; 1366x768, 1920x1080 at 125 %, 1280x720 at 150 %, 1024x600; tablet layout; on-screen keyboard; the foot against the old Start's sizes (owner: "the bottom section icon size and
font size should stay as before"); a folder opens directly under the row of its tile (owner). Every control by mouse, keyboard and finger, with a name for a screen reader; CPU and RAM opens Task Manager by each of them, and is plain words on the foot, with a background only under the pointer (owner).
Tiles and an open folder are a little see-through over the blurred wallpaper (owner), and their words keep 4.5 : 1 on a dark, a bright and a busy one. Long and odd names, 0, 5 and 300 apps, 0, 6, 40 and 100 pins, folders with 1, 8, 9 and 40 apps.

## Truth and safety
An empty, an old (2.1.87) and a damaged start.json; an older shell reading the new one; `>` runs exactly what was typed and only on Enter; `>kill` ends only the person's own processes of that app and asks first; an app installed or removed while Start is open; notifications' badges.

## Speed and battery
Opening, typing, unfolding and scrolling with `desk frames`; nothing at all while closed (strace or `/proc/PID/stat` over a minute); `desk check`, `desk long`, `desk log Traceback`; `tests/desk/stress NAME --only shell`.

# Gone through (25 December 2026, tests/desk, 1366x768; mouse, then a finger with stipc/touch, then keys)

After each step start.json, the screen, what is left behind (a faint card, a mark, a timer, "busy") and the next drag were looked at; after a run Start was closed and opened, and the shell started again.

## Drag and drop
| From, to | |
|---|---|
| Pinned: same row, other row, past the last | works. Mended: let go over the title or beside the cards after they had made way, it sprang back; now it stays where it was shown |
| Pinned onto an app | works: a new folder, opened. Mended: from an open folder the new one did not open |
| Pinned onto a folder, held on it, into its panel at a place | works. Mended: an app dropped on the folder it is in went to its end |
| Pinned onto Recent, All Apps | always unpinned, and said before. Mended: the words stood at All Apps also over Recent, and stayed there over the foot, the search box and the desktop, where nothing happens |
| All Apps, Recent to Pinned: between, onto an app, a folder, the rest of a row, nothing pinned, 60 pins | works; with 60 pins and 299 apps the page scrolls to the top in 7 s. Mended: the faint card stayed above when one went back down; "Drag an app here" lights up now |
| All Apps to an open folder; to All Apps | into it, at the place; nothing |
| Open folder: within, next page | works. An app put before the first of page 2 is the last of page 1 (one has left page 1): left, it is the place asked for |
| Open folder to Pinned | works. Mended: of a folder of two, the app left behind went to the end of the cards instead of the folder's place |
| Open folder to Recent, All Apps, its own row | out of it; its own row and card: nothing (mended, it took it out) |
| Open folder held over another folder until that opens | **mended: the app was lost to the drag, nothing dropped, and Start no longer closed by itself afterwards** |
| Folder along the cards, onto a folder, held on one, into its own panel, from its row to Pinned | works; never a folder in a folder |
| To the taskbar, desktop, foot, search box, A to Z | nothing, and the pointer says so |
| A search result, a file | cannot be dragged, as before |
| Escape during a drag | **mended: cancels.** The compositor tells Start of the key through a binding that lives as long as the drag. (Gtk.drag_cancel is not used: after it wlroots 0.18 gives no window the pointer until the next click. Files' finger backstop uses it: view.py `_drag_begin`) |
| Start closed, an app installed or removed in a drag; from the badge; two drags at once; past others only; 299 apps | works. Mended: closed in a drag, Start thought for ever that one was going on |
| A finger | held half a second, then dragged: everywhere as the mouse; up and down scrolls. **Mended: a quick slide sideways dragged the app under it instead of turning the folder's page** (kitetouch's rule: first hold, then drag) |

## Right click, Menu key, Shift+F10, a held finger
Menus on: card, folder card, recent, app in a folder, the folder's head and ground, app and folder in All Apps, best match, further app, file, command, program, the foot, the search box. None where there is nothing to choose: letters, A to Z, titles, empty places, a page of Settings, the web, `>kill`, a power entry.
All on the screen, also at the lower edge; Escape closes the menu only; the keyboard is back at its item; the item is marked. Mended: the menu of a card had smaller words than the others.
**Every entry pressed once**: Pin, Unpin (Start, taskbar), Add to folder, Move out of folder, Edit launcher, Uninstall in App Centre (opens Installed), Open, Close, Rename, Launch all, Remove folder, Downloads, Processor and memory, file: Open (a file, a folder), Open file location, Copy path;
command: Run in Terminal, Run without a window, Write it in the search box, Remove from the last commands; an app's own New Window; Insert Emoji. All did what they say.
**Mended: Escape while a folder is renamed kept what had been typed.** A name that is taken leaves the old one, without a word: left.

## By mouse, key and finger
**Mended: in the Power menu the arrow keys and Tab walked out into the apps behind it, and Escape closed Start.** Tab skipped Recent: mended. CPU and RAM opens Task Manager by all three. `desk check` finds nothing without a name.

## The second auditor's 17
1. Enter runs nothing that was not typed after ">": mended (startresults.NOT_BY_ENTER, startcommands.risky, power_entries). "power", "restart", "shut down", "sleep", "lock", "sign out" stand first and open the Power menu, unless an app's name begins so. A risky command among the last ones or the programs is written out by a click, not run.
2. Questions count after 600 ms, held keys are one press (startdata.Ask, Held): mended. 3. Edge and "Enter" follow what Enter means: mended.
4, 6. start.json: what does not belong is left out one by one; what cannot be read becomes start.json.bad: mended. 5. The first pins come from the person's own order, once (`pins_made`): mended.
7. Enter waits up to 400 ms for the files when only the web is there: mended. 8. Tab: mended. 9. Mode 0600, the hint, no secrets: mended. 10. Recent files on the thread, a file's kind asked without waiting: mended. 11. The sentence: corrected.
12. Three lines: mended. 13. No break in a word that is only a little too long; one of which "…" would show under 60 % is still broken: mended. 14. High contrast: mended. 15. 50 at a time: mended. 16. Full disk: told once, no .tmp: mended. 17. Leftovers: gone.

## Not tried
A real touch screen and the on-screen keyboard (the rig brings none up), a second monitor, a real indexer, a really full disk (the error was made), a screen reader by ear (the names were read).

## The shell that ended once: found and mended (26 December, 00:45)
Not Start: the **desktop**, and as old as its dragging. It came again with seed 72 of `stress --only shell` and after 50 drags of a small program that drags desktop icons while Start, quick settings and cards open and
close (the Python stack: `desktop.py`, `on_motion`, `drag_begin_with_coordinates`). GTK 3 takes the surface a drag starts from out of "the window under the pointer" (`gdk_wayland_drag_context_manage_dnd`); when a window comes or goes at that
instant there is none, the compositor is handed nothing, and libwayland ends the program: "Error 22 dispatching to Wayland display". `kitetouch.pointer_nowhere()` asks the same question first, `kitetouch.safe_drag()` does it for every widget
GTK lets drag by itself (Start, taskbar, tabs, Files, Preview, Phone). Proof: the situation forced in the desk, with the guard the shell lives, without it the shell ends. `tests/shell/test_safe_drag.py` names any drag that is not guarded.

## The second look (26 December, 00:45): the 17 are gone, four small ones mended
By the auditor who found them, on the merged code: nothing left that holds the release. Mended after it: an Enter pressed while the files of the earlier letters are still on show waits for the new answer; the Power menu opened by a word
has no row focused ("shut", Enter, Enter locked the screen); a page of Settings goes before an app that only has the word among its keywords ("bluetooth", "wifi", "sound"); a start.json that cannot be read just now is no first run and is not written over.
Not tried by either: a finger on glass, a hanging network drive, two screens.
