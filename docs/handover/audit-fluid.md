# The fluidity audit (branch `wip/audit-fluid`)

One of the two last audits (docs/AUDITS.md), 25 and 26 December 2026: every movement filmed on the laptop's graphics chip, looked at frame by frame, and mended.
**Proven in containers on a laptop, nothing of it on the phone.**

## How to film
`tools/local plugins`, then `tools/local run OUT --fluid [GROUP...] [dark 1.3 1.6 saver reduced]`. Groups: home, app, kit, settings, media, tools, talk, ring,
cards, turn, lock, first, hands, ten, across; `script` runs OUT/script.py. `SLOWER=50` before it gives all programs half a processor. The browser:
`GPU=1 tools/local browser OUT ways`. For each movement there is a contact sheet (`OUT/GROUP/NAME.png`; red: later than a frame) and in `films.json` the
numbers that `tests/mobile/fluid/film.py` explains; `LIMITS` in `ways.py` fails a run.

## The movements
Before and after, on the laptop (Intel graphics, 60 Hz; one of its cores does perhaps three times what the A8's fast ones do). *First*: ms from the finger to the first frame that shows something (a tap's
finger stays 60). *Lasts*: ms to the last pixel, the finger's part included. *Late*: refreshes missed. *Chip*: screens copied from programs to the chip in the whole movement.

| Movement | PHONE-UX.md | First | Lasts | Late | Chip |
|---|---|---|---|---|---|
| Start up, half and back down | spring 1.0 / 0.30 s | 9 to 11 | 520 to 574 | 0 | 2.2, 1.2 |
| Start: list thrown up, back | follows the finger | 58, 62 to 58, 32 | 500 | **16, 14 to 0, 1** | **14.9, 15.8 to 4.4, 3.2** |
| Start: search, with the keyboard | one movement | 25 to 18 | 496 | 1 to 2 | 5.8 |
| Home: page | follows the finger | **63 to 33**; from the wallpaper it did nothing | 543 | 3 to 1 | 9.2 (a third of the screen a frame) |
| Folder and app menu, open | sheet, 0.30 s | **141 to 77** | **2 frames to 18** | 4 to 0 | **4.0 to 1.4, 2.1** |
| Folder, away | sheet | 48 to 18 | 2 frames to 20 | 4 to 0 | 4.1 to 0 |
| Shade down, up, half | sheet, 0.30 s | 18 to 23, 9 | 599, 407 | 0 | 1.1 |
| Notifications thrown | follows the finger | 18 to 23 | 575 | 3 to 1 | **25.8 to 6.2** |
| Page in Quick settings | 240 / 200 ms | 3 | **a cut to 227, 216** | 5 to 0 | 1.1 |
| Reply in the shade | one movement | 65 to 73 | 404 | 0 | 2.9 to 6.3; the field **was under the keyboard** |
| Notification swept away | follows the finger | **148 to 19** | 170 | 0 | 0; **it opened its app** |
| Password question with the keyboard | sheet | 76 to 38 | 458 | 0 | 5.9 to 4.7; lay over the keys |
| Volume, notification, power menu | 180 / 120 ms | 37, 35, 52 | 161, 164, 100 | 0 | 0.1, 0.2, 1.1 |
| App opens, cold and running | icon at once, 120 ms fade | 80, 64 | 272 + fade, 493 | 0 | 1.9, 0.8 |
| App to Home, sideways, Task view | spring .86 / .34 s | 27, 23, 26 | 430, 477, 774 | 0 | 1.5, 1.9, 2.0 |
| Card thrown away in Task view | spring | **52 to 8** | 453 | 5 to 0 | **26.9 to 0.1** |
| Page forward, back by finger | 240 / 200 ms | 2 (58 after the lift), 18 | 220, 436 | 0 | 3.2, 1.0 |
| Sheet of an app: open, pull, away | 0.30 s | 11, 2, 61 | 552, 730, 429 | 3, 0, 0 | 3.4, 0.7, 0.1 |
| Long list thrown | curve of the kit | 11 | 1,755 | **11 to 2** | 9.8 |
| Settings, App Centre, Files, Photos, Music thrown | | 4 to 7, Settings 56 | 640 to 840 | **3, 12, 10, 9, 11 to 0, 3, 1, 1, 0** | 6.4, 9.3, **11.3 to 6.4, 8.9 to 5.8, 16.7 to 9.1** |
| Field low on the page, with the keyboard | one movement | 41 to 16 | 483 | 0 | 5.0 to 4.0; two pictures passed each other, the title moved |
| Conversation: keyboard comes, goes | one movement | 15, 33 | 472, 568 | 0 | 2.8, 1.1 |
| Row swiped away | 200 ms | 4 | 528 | 0 to 2 | 3.9; it ended with a snap |
| Files: tab, folder, chip | tab at once, page 240 ms | 2, 5, 3 | 19, 219, 252 | 6 to 0, 0, 6 | 2.3, 3.1, 3.9; **each came empty first** |
| Photo: open, next, zoom | page; follows | 5, 9, 230 (waits for a second tap) | 222, 454, 199 | 0 | 2.8, 2.5, 0 |
| Notes scrolled | follows the finger | 80 to 54 | 1,220 | **32 to 0** | a screen a frame, see "Left" |
| Lock comes | 200 ms | 600 to 700 (its program starts) | 161 | 0 | 2.0 |
| Lock: pulled up, let go | follows; 200 ms | **after the lift only to 46, 32** | 346 | 4 | drawn by GTK, see "Left" |
| Wrong PIN, right PIN | 3 x 8 px, 300 ms; 200 ms | | 218, 174 | 0 | 0 |
| Turning the screen | turn and fade, 250 ms | waits 80 to 230 for the windows | **76 (a cut, black halves) to 234 to 302** | 3 to 0 | 3.1 to 6.4 |
| Call answered | none said | 73 after the lift | **a cut to 74** | 0 | 2.1 |
| Browser: page thrown, menu, tabs, address | follows; as a page and a sheet | 56, 11, 206 (its picture is taken first), 3 | 1,083, 506, 224, 668 (the keyboard after the page) | 0, 1, 0, 0 | drawn by the processor in this test |
| Reduced motion | 120 ms fade | as above | 71 to 80 | 0 | as above |

With all programs on one processor nothing of this changes. With half of one (`SLOWER=50`) what a program has to draw first comes later: a page 137 ms after the lift instead of 61, a
folder 62 instead of 16, the first step of Home's page 80 instead of 33, a flick 0 to 5 frames late; what the compositor moves stays whole. Ten apps open cost Task view nothing (11 cards: 0 to 1 late, 2.7 screens); an app that gets a seventh of the
processor scrolls late (11 frames of a flick), and Home, opening and Back stay whole, as the compositor does them from pictures.

## Found and mended
**High.** Home's pages turned only from an icon, and Start's list did not move from its soft lower edge. A notification that was swept away opened its app; on the lock screen a pull that began
on one and was taken back did too, after the PIN. The lock screen stood still under the finger, and its page vanished in one frame. The reply's field lay under the keyboard. Start and the
notifications sent the whole screen to the chip in each frame of a scroll. A folder and an app's menu came in two frames of 50 ms. Every first glide stood for a fifth of a second (a title that got smaller
by its font's size). Turning the screen: half a screen of nothing, then a movement upside down and through the dark, and a jump; turned by hand it did not move at all.

**Medium.** Two pictures of a page passed each other when the keyboard came, and the title row went along. Start's search jumped up and left a hole. A password question lay over the keyboard. Springs ended
with a step of up to three pixels, scrolling moved in steps of three. The shadow of Back's page went out in one frame. Pages in Quick settings cut. Tabs and the round button came back after the
movement. A row that was swiped away left with a snap. A call that was answered cut. Folders, tabs and chips of Files came empty, Network said "off" until it knew better. New rows laid the whole window
out again in a fling (Files, Photos, Music). Notes took 41 ms a frame. Task view with more than four apps: names and cards over "Close all"; its count was an empty pill at first. Subtitles under the
player's bars. A letter in Start's search built the page three times.

**Low.** The calculator's 0 went out with the focus; GTK's drop under a text cursor stayed behind when the keyboard went, and took touches; the keyboard went after each text that was sent; the status bar's
signs came back late; full-screen cards grew with a bright edge; a sheet of the first start darkened the page before it came.

## Tests that would catch it again
Films by number in `tests/film/scenes.py`: `shell_sheet`, `note_in_hand`, `pages_in_a_shade`, `start_typing`, `head_stays`, `many_tasks`; the springs' last step in `motion-spring.cpp`; a list between two
pixels and a fling's end in `test_strips.py`, `test_curves.py`; the lowest field under the keyboard in `typing_toolkits.py`; and `LIMITS` in `tests/mobile/fluid/ways.py`, which found one of this
audit's own faults (a field that was led under the keyboard). **Without a test:** the direction of the turn's picture, the lock screen's page in the hand but for "ends where it began".

## Left, and why
- An app that comes by itself (a call over another app) grows from 92 % and shows the app below around it for a quarter of a second.
- **Notes: mended, [media-rest.md](media-rest.md).** It painted its whole window in each frame of a scroll: 14 ms of processor time on the laptop (41 before), so perhaps 25 frames a second on the phone. The pages would have to
  become pictures under the window as Photos' are (`kitemedia/under.py`, `Sprite`), with ink, lasso and typing over them: a day's work and a risk for what somebody writes.
- **The lock screen's page in the hand** is painted by GTK, 10 ms a frame here: no program can hand the compositor pictures to move over a lock. If it stutters on the phone, `RISE` smaller, or
  no fade (`phonelock/screen.py`, `_draw_ground`).
- **Home's pages** send a third of the screen in each frame: 3 to 4 ms of the shell here. Good enough on the laptop; strips sideways if the phone says otherwise.
- A letter in Start's search takes 26 ms of the shell for each picture (44 before): what is found is laid out anew.
- Clock's, Music's and Phone's tabs take 90 ms the first time, when their page is made. Never empty, but late.
- With reduced motion the search field is away for two frames until Start has drawn it above the keyboard.

## Only the phone can tell: on the first day
1. `kite-wf call kite-mobile/frames '{"clear": true}'` after each of these, ten times: Start up and thrown, a card to Home, the shade, a list in Settings, the keyboard in Messages. *Late* above 1 in 20 is a finding; *work* above
   6 ms is the compositor's fault, else it is the program's.
2. The same with `KITE_STRIPS=0` for one app: three layers instead of one may cost the Mali more than they save the processor.
3. Film the phone with another one at 240 a second: finger and card in one picture. More than three of its frames (50 ms) between them is a finding; the panel and the touch controller have their own share.
4. Lock and pull up slowly; scroll a full page in Notes; turn the phone with a list, a photo and Home in front.
5. After five minutes in the hand, warm: once more 1.

**For the first day, from the main session (26 December):** the very first swipe along the bottom after a start stood still for half a second in the virtual machine (the compositor compiles
what it draws with; software drawing). On the phone: restart, sign in, open two apps, swipe between them once, then `kite-wf call kite-mobile/frames`. If that first one is late by more
than 50 ms, the drawing programs have to be used once, unseen, while the sign-in's Welcome picture stands.
