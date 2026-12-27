# Everything still open, area compositor (branch claude/all-compositor, for KiteOS 2026.12.22)

New: **kite-wayfire** patches 25 to 38, **kite-wayfire-plugins** (kite-overview, kite-decor, kite-place, kite-peek), small parts of **kite-shell** (kite-session, crashnotice, journal, report, randr). Built with the
packages' own scripts, filmed at 100 % and 125 % and with the address sanitiser, and tried on the desk (`--over`) beside the released build.

| Point | State |
|---|---|
| A1, a question that closes gives the keyboard to another app | done: patch 25. A dialog's window, and what else is open over it, count as used right before the dialog, each time the dialog gets the keyboard; so whatever order things close in, the parent is next. Minimised, on another desktop, gone as well, a panel that has the keyboard, X11, full screen: film `dialog_closes` (38 checks; 7 fail in Debian's Wayfire). Desk with the real Files: Properties, Calculator to the front, Files again, Escape: Calculator had the keyboard before, Files has it now |
| A2, the crash without an explanation | **not proved, but no longer without suspects**: below |
| A2, the next one can be explained | done: patch 33, below |
| A3, the yellow picture; A4, the lock's first picture; A5, previews without the app's name | were there (patches 19 and 18, `kite-peek`'s `draw_title`), and are in the films `lock_page_dies`, `locked` |
| docs/audit/3-windows-fluid.md | gone through: all of it is mended or its part was replaced (Task view, gestures) but two matters of taste: titles in the middle or on the left (A3-16), and movements off in Battery saver (A3-18). Left to the owner |
| from the apps' helper: Super+P from "only this screen" to "only that one" closes Task view | done: `kite-overview` waits on Wayfire's stand-in screen for the idle that knows whether another one has come. Film `the_other_screen_instead` |
| a pen put down while the mouse moves a window: it hangs on the pointer | done: patch 35, the mouse's button counts as let go of when the pointer is switched off. Film `a_pen_comes_near`, move and resize |
| kite-lock ends with a protocol error when the only screen goes | done: patch 36. A screen that was switched off (not unplugged) kept its lock surface, and wlroots allows one a screen. Film `locked_while_the_screen_goes`; desk: the same kite-lock process before and after, the desktop never seen |
| two identical monitors without serial numbers share a side | done: `randr.told_apart`; tests/shell/test_twin_screens.py. (kite-screens knew twins already) |
| a shell that stands still misses events after about 130 | done: patch 30, it is disconnected, and `wf.Watch` connects again and reads everything anew (`again=`, was there and could never happen). Film `odd_requests` |
| found on the way: a window that had faded away for the taskbar's peek stayed invisible when it was an X11 one that hid and came back | done: `kite-peek` |

## The crash of 26 December, 08:58:20
Status 255 is Wayfire's own signal handler: a segmentation fault, or an assertion (abort); wlroots' assertions are on in Debian's build. Its log was lost, so no more is known than "as the Phone app was starting".
Instead of repeating random use of the desktop, a **crowd** of small, badly behaved programs (tests/film/crowd: Wayland and X11, menus, dialogs, panels, drags, tokens, input methods, killed at any moment, with input, IPC and
screens that come and go) ran under the sanitiser. Each fault it found is mended and has a scene in `tests/film/ends.py`; the released Wayfire falls over every one of these scenes (checked; `x_hides_and_is_back` only with the sanitiser):

1. **An X11 window hides, or closes, or changes its kind, while it has been asked for another size** (patch 28): Wayfire stayed on its freed surface's commit event for up to half a second, and taking the listener off wrote two pointers
   into memory that was somebody else's by then. The session ends a moment or minutes later, wherever that memory is used next: **"as an unrelated program started" is what this looks like, so it is the best suspect**, if an X11 program had
   been running, which nobody knows. Upstream still has it (`handle_dissociate()` was written for it, and is never called).
2. A program starts and makes its text input just after an X11 window hid while it was being resized (26): the input method's plug-in, always loaded, reads the freed surface.
3. A menu that Wayfire closed because another program's window came, whose surface is named once more by its program: to come to the front, to keep the screen on (27; the second was new since the night before, patch 23).
4. Menus of menus closed while a keyboard grab ends (27): closing one moved the keyboard, which closed all of them once more from inside.
5. A window closes while it is asked for another size, and the time for that runs out between the two halves of its end (27); the moment is very short.
6. A window or a menu configured before its first commit that shows itself and hides (27), also one that wlroots configures by itself: an assertion.
7. Two windows made each other's parents (37): the session stood still, or ended with a full stack.
8. A screen unplugged while a window on it is just opening and has a dialog older than itself (38): an assertion of Wayfire's own, named by patch 33's record.
9. Panels with margins larger than the screen, a panel's first change of layer (29). 10. A dialog asked to fill another screen (31): the session ended, with 0. 11. An IPC request with a value of the wrong kind (30).
12. A full-screen surface without a picture (32), and a listener that takes itself away over a click (34): by reading, no crash seen.

**That one of them was the crash of that morning is not proved, and cannot be any more.** Compared too with what upstream mended since (Wayfire 0.9 to December 2026, wlroots 0.18.2 to 0.18.3 and later): 27, 29 and 30 take over e7ae118b,
4fa04d44, 220a7a43, a1d73f58, f3086016, 03ba88ee; of wlroots' nothing that applies is left.

**Why the sanitiser said nothing about the first for two days:** `wl_list_remove` is libwayland's, which is not built with it, so a write through a stale listener was invisible, in CI too. Only the normal build at 125 % ended, each time
somewhere else; glibc's `MALLOC_CHECK_=3` showed that memory was written over, and valgrind who did it. `tests/film/lists.c` now puts instrumented lists before libwayland's in every `ASAN=1` run. A clean sanitiser run proves only what
the sanitiser sees: always run the crowd with the normal build as well (the `films` and `at-125` jobs do).

## The next crash (patch 33)
What an installed KiteOS kept until now was worthless: Wayfire asked `addr2line`, which only developers have, and printed what happened to be in memory. Now `~/.local/state/kite/wayfire-crash-<time>.log`: signal, address, each step as
library + offset + build id, and the last 48 things that happened (windows by app id, never by title; requests over IPC). kite-session adds the end of that session's log at the next sign-in and keeps the newest five; "Report a problem"
takes three along; one notification says so. `scripts/explain-crash.sh RECORD SYMBOLS...` gives the lines; the symbols are files of the release and of build-compositor.yml's run (`kite-*-symbols_*.tar.xz`, 53 MB), and no computer fetches them.
Tried with the real packages: a killed Wayfire, down to `main.cpp:445`. Costs nothing while nothing happens; a line of at most a hundred letters is copied for each event. It also ends within five seconds where the old handler could wait for ever (a screen that stands still).

## What only a laptop can show
Two real screens (Super+P with Task view open; locked, with the lid closed and a monitor); a real pen beside a mouse; a crash inside the graphics driver.

## For the main session
- Versions: kite-wayfire **+kite4** (scripts/build-patched.sh), kite-wayfire-plugins **0.5.44** (meson.build), kite-shell. Neither compositor package needs the other new: old plug-ins with the new Wayfire send a decoration's
  configure too early as before; new plug-ins with an old Wayfire do no harm. kite-shell's crash notice is silent without kite-wayfire +kite4.
- No new dependency for computers. An updated one needs a sign-out for all of it.
- build-iso.yml's publish job now also needs the artifact `kite-symbols` (made by `debs`), and puts it on the release beside the packages; `kite-packages.sha256` lists only .debs, as before.
- The films' image has python3-xlib now (its cache key changes with the Dockerfile).
- To tell the phone's project: patches 26 to 30, 34, 37 and 38 are for it as well, and tests/film/lists.c.
