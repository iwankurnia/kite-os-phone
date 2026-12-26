# Audit: the shell (taskbar, Start, Quick settings, notifications, Task view, desktop, dialogs, tablet layout, keyboard)

Kept current at every commit. Rules: docs/AUDIT-2026-12-25.md.

## Mended
- wf.py: a connection to the compositor that was cut (its socket full while the shell stood still) opens again after a second and its owner looks
  at the state anew (taskbar covering, layouts, Task view, Sticky Keys, "Not responding", Mica); a length after a cut is not believed. tests/shell/test_wf_watch.py
- Clipboard card (Super+V): a switch in the head, as in Quick settings' pages, instead of a "Turn on" button (the hotspot's "Turn on" answers a
  question with Cancel beside it, and "Turn on Wi-Fi" in Cast is the remedy for an error: both stay buttons); a small picture is no longer blown
  up and blurred; the chosen row no longer goes wholly blue for a moment (the theme's shadow fade)
- Quick settings, Wi-Fi: the password being typed was wiped at every change of the list during a search (each refresh built the row's inside anew);
  rows no longer move from under the pointer or while one is open (new networks come last until the pointer leaves); a row opened at the list's
  end comes wholly into view (Connect was below the edge); WPA3-only, WEP and open-but-encrypted networks connect with the right kind of key, a
  work network (802.1X) says that Settings asks for the user name; the switch goes back when it is refused (Wi-Fi, Bluetooth)
- Quick settings, Bluetooth and VPN: the button under the pointer was made anew every 300 ms during a search, so presses were lost; a device that
  would not disconnect said "Could not connect"
- Quick settings: tiles, sliders, page switches and the password field have names for a screen reader; the page dots can be hit (18 px) and
  reached with Tab, Page Up and Page Down turn the tiles' page (the second page could not be reached by keyboard); the search ring is as large
  as the Refresh arrow
- Quick settings on a small screen (720 or 768 px at 150 %, large text, Now playing above): the card ran off the screen and its strip lay over the
  list; a page now holds as many rows of tiles as fit, and every list scrolls sooner
- Smallest words of the taskbar, Quick settings, calendar and notifications 11.3 px -> 12 px; explanations wrap instead of being cut at 125 %;
  the hotspot's "Made when you first turn it on" was cut; the chosen one of a list is told to a screen reader
- tests/desk: --scale was forgotten when the shell read its settings (every desk ran at 100 %)
- Notification cards: a body of many short lines made a card taller than the screen; cards that together do not fit leave oldest first (into the
  list); three long buttons no longer make the card wider; cut buttons have tooltips; no hyphens put into long words
- Notification list: "Show all" and an action button also counted as a click on the note (it was opened or marked read), and any new notification
  folded a text shown in full; rows that did not change stay, so a press is not lost
- Start: long words without hyphens; Menu and Shift+F10 open a tile's or a file's menu; a long search or file name does not widen Start; a folder
  name that cannot be used goes back to what it was
- Desktop: icon names (and their cells) follow the text size; a long file name wraps in its dialogs, as in the password, "Not responding" and
  permission dialogs, whose fields have names for a screen reader
- Task view: a taskbar preview left open lay over the windows it shows; none opens while it is up
- Taskbar: a program without an icon has the same one as in Task view, not an outline of a window; long app names are cut in the menu
- Emoji: a long name made the card wider; Start, emoji, dialogs: no dashed line at a field's edge when the text goes on; pale words (Start's and
  Task view's hint, "No apps match", a file's folder, the calendar's day names) are dark enough to read
- Taskbar by keyboard (Super+T): the Menu key and Shift+F10 opened nothing (the made-up press was refused), now the app's or tray icon's menu
- A bar button (tray arrow, clock, Quick settings) lost its only words while its card was open; kept for a screen reader

Second pass (keyboard, tablet layout, Task view, desktop, pop-ups, services that go):
- On-screen keyboard: Start's foot and half of Quick settings lay under it; its button closed the card it was wanted for (Wi-Fi password, Start's
  search); both fit above it now and follow it up and down (autohide.taken, set_keyboard), the open network's row stays in view
- On-screen keyboard: the backtick could not be typed on any page (it has the place of the second full stop on the #+= page)
- Tablet layout: a shade opened with the keyboard up was half hidden: the keyboard goes; while a password field has the focus its button lies over
  the shade (there was no way to call it before)
- Tablet layout: Start ran over the dock by the status bar's height on a low screen
- Tablet layout: the dock's "More apps" opened as a shade in the far top corner with crowded icons: over its button, at the dock's tile size
- Tablet layout, with the mouse: notification cards lay over the calendar that drops from the clock (they go into the list, as under a shade); the
  bell and the clock were both marked open; the status icons' tooltip lay over Quick settings; the bell had no name for a screen reader
- Notification shade: x, tick and chevron 24 px -> 32 px for a finger; the time and date over a light wallpaper have a firmer shadow
- Desktop: with the desktop's menu as the first thing clicked, a new folder's name could not be typed and the arrow keys did nothing (no keyboard)
- Desktop: the name of a selected or pointed-at icon was white on pale blue over a light wallpaper: on the accent's tag, as long names already
- Task view: the search field no longer grows by its "Enter: search in Start"
- Microphone, camera and screen signs: a lighter red on the dark bar (2.6 : 1 before)
- Two tests of Settings' keyboard page follow its new code

## Looked at and left as it is
- The taskbar's "568 px at least" is only what it holds at that moment: with less room fewer apps stay on it (tried at 853 and 533 px, text 125 %)
- Show desktop's 8 px sliver, cards in front of Quick settings and the calendar, Power menu without a question: the owner's decisions
- Switch or button: hotspot's question, "Turn on Wi-Fi" in Cast, "Turn on Battery saver" on the battery card are commands
- Second pass, nothing found: split and floating keyboard, Shift and Caps Lock, Task view with nine desktops, 40-character names, an empty name and
  14 windows at 125 %, by keyboard only; Now playing with long names; Super+P and Cast without a second screen; power menu; volume pop-up; preview
  of nine windows; `desk long` on Start, its search, every page of Quick settings, calendar, clipboard, emoji and the microphone's card (only fixed
  words can make them wider); NetworkManager, UPower and BlueZ gone and back (the tiles and icons go and come back); battery at 12, 5 and 100 %
- After NetworkManager's stand-in comes back the bar says "Not connected": libnm itself has no access point from it, a matter of the stand-in
- Preview titles are cut in the middle ("Docu... - Files"): a decision written down in kite-preview.hpp
- tests/desk/stress: seed 21 (tablet layout, dark, 125 %, 100 s, shell only) and 33 (desktop, light, 125 %, 70 s) without a fault
- Random use of the shell for 90 s (tests/desk/stress, seed 7): nothing broke, no growth; opening Start and Quick settings holds the loop up 74 ms at most

## Left / could not check
- Real hardware and services: hotspot turned on, casting, KiteOS Phone, fingerprint and face in the permission dialog, two screens, a real polkit
  or keyring request (the permission card was drawn with made-up words), a real Wi-Fi with WPA3 only, OWE, WEP or 802.1X, a compositor that cuts
  the connection by itself (tested on a socket)
- The camera's and the screen's sign with a real camera or a shared screen (only the microphone's was lit); several fingers on the keyboard at once
- On a screen 480 px high (720 at 150 %) in the tablet layout, by mouse, with the keyboard up, the foot of Quick settings touches the password field
  by some px (the field can be read and typed in); on the desktop layout the main page is 7 px too tall there
- tests/shell/test_cast_media.py::test_remux_to_rtp_with_the_wfd_pids_and_continuity fails here; nothing of Cast's engine was changed

## Proposals
- A critical card (battery low) stays until it is closed and lies over Quick settings' sliders and Start's foot on a small screen: let it go into
  the list when Quick settings, the calendar or Start opens under it
- With the calendar's list open, new cards say the same twice and cover the list: straight into the list, as the tablet layout's shade does
- Previews of an app's windows: leave out the app's own name ("- Files"), so that more of what differs is seen (compositor plug-in)
- Shared (kite-ui.css): the theme's dashed line at a field's edge (undershoot) shows in every app's entries; the shell's are clean now
