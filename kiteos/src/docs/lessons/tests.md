# Lessons of the phone project: the tests

Branch claude/lessons-tests, 26 December 2026. One line a lesson, then what each test sees and does not see.

| Lesson | State |
|---|---|
| mobile-kit 1, pictures of every window at each push | Done: `tests/desk/pictures`, `.github/workflows/pictures.yml` |
| browser 2, a test compositor for the shell's and the apps' windows | Done with it: the desk (`tests/desk/desk`) now also runs without KiteOS and without a graphics chip, in a container (`tests/desk/ci`) |
| audit-kit's table, a memory test that proves itself | Done: `tests/desk/memory` |
| modem 1, network code against simulated Wi-Fi cards | Done at each push in a container (`tests/wifi`); in the VM test for information only: on the released 2026.12.19 (run 51856829192, 40 s of 23 minutes) all steps came to an answer, and the one that failed is the fault in that release (devices not counted). After two or three releases it may be made red there |
| motion 1, films | Not here: the compositor's helper |

## The workflow "Pictures"
On pushes to main and claude/** that touch packages/, compositor/, patches/wayfire/, tests/desk/ or tests/wifi/, and by hand. The runner has no KiteOS: `tests/desk/ci/Dockerfile` makes a Debian 13 with the last release's
packages unpacked in it (patched Wayfire, plug-ins, icons, fonts, Fluent's theme); the checkout lies over it as on a laptop. What the checkout changes in compositor/ or patches/wayfire/ is built and laid over it too
(`tests/desk/ci/plugins.sh`). Image and plug-ins are kept in GitHub's cache; a branch sees main's cache and its own, not another branch's.

| Job | Minutes | What it does, and when it is red |
|---|---|---|
| prepare | 0.2; 2 to 6 when something changed | the image, the plug-ins |
| light, dark, text, small | 3 to 4 each, beside each other | some 90 pictures each: every app's window, the login page, first-start setup, Settings' 25 pages scrolled to their end, notifications, the calendar, Quick settings and its pages, Start (its lists, two folders, three searches), Task view, the lock page. light 1366 x 768; dark 1920 x 1080 at 125 %; text at 125 %; small every app at 360 x 400. Red for: words cut off without "…", words under 4.5:1, a control without a name, something reaching out of its window, a window that does not open or close or stays larger than 360 x 400, a traceback or CRITICAL in the log. Everything else is in report-*.txt |
| random use, seed 1 and 2 | 2 each | `tests/desk/stress`, a minute |
| what stays in the memory | 5 | Files' window and Properties, Settings' window and pages, Quick settings, the calendar, Start and its folder, opened and closed 20 to 52 times each |
| Wi-Fi, hotspot, flight mode | 2.5 | four software cards: join, wrong password, change network and back, the hotspot beside Wi-Fi with a guest who gets an address, flight mode there and back |

Pictures, reports (index-*.html shows both together) and logs are the run's artifacts for 7 days, some 50 MB a run. By hand on a KiteOS laptop: `tests/desk/pictures OUT --only start calendar`.

**The tests prove themselves.** Each picture job first opens `tests/desk/ci/fault.py`, a window with a grey word on a grey card, a faint word, a cut one, a nameless button, a label across the edge and a traceback, beside
the same things done well: every fault has to be named and nothing else. The memory job first loses 32 KB on purpose at each opening. On 26 December a rule that made Settings' words #9a9a9a turned all four looks red
(1,688 lines, each with the word, its place and both colours; run 51849864083).
**What is certain:** a colour counts as pale only when the picture and the style both say so, twice 0.6 s apart, on an even ground; what lies faint behind an open card, and what is switched off, does not count.
**What stays** is in `tests/desk/known` with the reason: three lines.

## Found by it and mended
- **Start took no click** after a folder was closed together with Start (Escape twice). Reported; mended by the main session.
- **White words on accent buttons** had 4.1 to 4.2:1: the button was 6 % lighter than the accent at its top and 8 % under the pointer, and the accent is made for just 4.5:1. The gradient begins at the accent now
  and goes 5 % darker; GTK 3, GTK 4, the lock page, the system dialogs and Qt's style (tests/shell/test_accent_words.py).
- **The hotspot counted only who was there** when its page opened: `iw event` writes "kiteap0: new station …", without the card's number the code asked for (tests/shell/test_hotspot.py).
- The search button in GTK's dialogs to open and save a file had no name. Notes stayed 366 px wide. The keyboard's ring in Settings' list stayed on the page before when another program opened a page.
- **Settings' window stayed in the memory**, 710 KB at each opening. The apps' helper had mended it at the same time (3a3d0249); with it, 39 KB in the first openings and then less.

## What it cannot see
- A real graphics chip, screen, touch, pen, camera, sound and battery; how fast anything is (llvmpipe on a server); films of motion (films.yml).
- Task view is drawn by the compositor: a picture, nobody checks its words. The same for what a program draws by itself: names under Files' icons, Paint, the calendar's days as far as they are no labels.
- Text fields' contents and hints are not measured for contrast. Colours only with the default wallpaper and accent. No other language than English.
- What is not in packages/, compositor/ or patches/wayfire/ is the last release's: Qt's style, the login screen's compositor, the phone's tools.
- Only the first page of the login screen and of setup, menus and dialogs only as far as the list in `tests/desk/pictures` names them.
- A real Wi-Fi card allows less at once than a software one: the hotspot beside Wi-Fi proves the code, not the card. polkit's question is not in it (it runs as root).
