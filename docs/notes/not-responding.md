# Not responding: close or reopen unresponsive apps (2026-12-05)

Owner's request: "Close or reopen unresponsive apps, like in Windows." Every
recommendation of the research pass was approved. These notes are the
hand-off; fold them into docs/DESKTOP2.md ("Contracts between the parts",
kite-apphost) when that file is free.

## What it does

- **Compositor, `kite-hang`** (kite-wayfire 0.5.12,
  `compositor/kite-wayfire/src/kite-hang.cpp`, rules in
  `kite-hang-state.hpp`): pings a program only when its windows are used (a
  click or key press, at most once per program every 2 s; the keyboard going
  to it; a close attempt). 5 s to answer for Wayland apps
  (`[kite-hang] timeout_ms`, set on wlroots' xdg-shell), wlroots' fixed 10 s
  for X11 apps that take part in `_NET_WM_PING`. A timeout marks every window
  of the program: a veil (white 50 % light, black 40 % dark and mixed) and a
  "Not responding" pill near the top (Task view's pill colours and font),
  faded in over 150 ms (none with reduce motion); kite-decor's titles get
  " (Not responding)"; clicks, touches and keys for it are dropped with their
  releases (`swallow_input`); a click into it, kite-decor's close button or
  Alt+F4 sends `close-asked` instead of a close request. It responds again
  at its first commit, or when the 5 s recheck (only while something is
  marked) finds the last ping answered.
- **Shell, `kiteshell/hang.py` + `hangdialog.py`** (module `hang` in
  app.py's list): watches `kite-hang/watch`; on `close-asked` shows the
  system dialog "Files is not responding" with Wait for the program to
  respond (default, Escape, a click beside it), Close the program, Close and
  reopen. For kite-apphost's apps the line names the others: "If you close
  it, Text Editor and Settings will close too, and any work in them that is
  not saved will be lost." The dialog closes itself on `responding`.
- **Closing**: SIGUSR2 first to KiteOS Python programs that catch it
  (faulthandler: stacks in the session log), then SIGTERM, then SIGKILL after
  3 s if /proc's start time still matches. Only the person's own processes,
  never the shell or init. **Reopen**: once a pidfd says the process exited
  (250 ms later, so the bus name of a dead kite-apphost is gone), the app's
  desktop file is launched (found with Task Manager's own `AppIndex.find_id`:
  desktop id, StartupWMClass, reverse-DNS stem). No tabs or folders come back.
- **Taskbar**: Close window(s) asks `kite-hang/ping {"id", "close": true}`
  first; a hung window gets the dialog instead of a close request, the
  others are pinged, and a close they never answer brings the dialog too.
- **Task Manager**: rows of a program with a marked window read
  "… (Not responding)", from `kite-hang/state` at each refresh of the
  Processes page (so only while it is open). End task is unchanged.

## Contract (for DESKTOP2.md)

| Method | Data | Answer |
|---|---|---|
| `kite-hang/watch` | `{}` | events `{"event": "kite-hang", "state": "hung"/"responding"/"close-asked"/"gone", "reason": "click"/"close" (close-asked only), "view": {"id", "pid", "app-id", "title"}}`; `gone`: a marked window went away |
| `kite-hang/state` | `{}` | `{"hung": [ids], "views": [view, ...]}` |
| `kite-hang/ping` | `{"id": n, "close": bool}` | `{"hung": bool}` |

`kite-shell-config` OWN_ADDONS: `("kite-hang", "ipc-rules")`. kite-decor reads
the mark `kite-hang/not-responding` on the view and emits
`kite::hang::close_request_signal` on core (`src/kite-hang-mark.hpp`).

## Files

compositor/kite-wayfire: `src/kite-hang.cpp`, `src/kite-hang-state.hpp`,
`src/kite-hang-mark.hpp`, `metadata/kite-hang.xml`, `tests/hang-state.cpp`,
`meson.build` (0.5.12; xdg-shell-protocol.h made by wayland-scanner),
`src/kite-decor.cpp` (title suffix, close button), `README.md`.
`scripts/build-compositor.sh` (wayland-protocols, libwayland-bin; hang-state
not shipped). `.github/workflows/build-compositor.yml` (by hand only).
kite-shell: `kiteshell/hang.py`, `kiteshell/hangdialog.py`, `kiteshell/app.py`,
`kiteshell/taskbar.py` (close_windows), `usr/bin/kite-shell-config`
(OWN_ADDONS), `usr/bin/kite-tasks` (Not responding label).
Tests: `tests/shell/test_compositor_hang.py`, `tests/shell/test_shell_hang.py`.

## Verified on the Fujitsu (2.0.14, no compiler there)

- The shell tests above and the neighbouring ones (compositor, taskbar,
  Task Manager, sticky keys, theme mode) under a pytest stand-in: all pass
  except tests that need fixtures the stand-in lacks.
- The dialog shown from the repo with fake events, three variants
  (kite-apphost with two others, Terminal alone, an X11 window without a
  pid: Wait only), screenshots looked at; it closed itself on `responding`.
- The kill sequence on a throwaway `python3 -c 'import time; time.sleep(600)'`,
  stopped with SIGSTOP: SIGTERM stays pending, SIGKILL at 3 s ends it, the
  pidfd fires and "reopen" runs 250 ms later (launch stubbed).

## Not verified (needs the compiled plug-in)

Everything in the compositor: that it compiles (written against Wayfire
0.9.0 and wlroots 0.18.2 sources, read on GitHub and sources.debian.org; no
compiler on this laptop), the ping timing, the veil and pill drawing, the
fade, input dropping, Alt+F4, kite-decor's suffix, the X11 atom check, and
the live dialog flow. Run the "Build compositor plug-ins" workflow by hand
to get the .deb.

## Test recipe once the plug-in is built

1. Install the artefact's `kite-wayfire-plugins_0.5.12_amd64.deb`
   (`sudo apt install ./kite-wayfire-plugins_0.5.12_amd64.deb`), then
   `kite-shell-config build` (adds kite-hang after ipc-rules) and
   `kite-shell-action restart` (the shell starts watching). Check:
   `kite-wf call kite-hang/state` answers `{"hung": [], ...}`.
2. **A program of its own**: open Terminal, `pgrep -f kite-terminal`, then
   `kill -STOP <pid>`. Click into its window: nothing for up to 5 s, then
   the veil and pill fade in, and the click asks for the dialog
   (`close-asked`, reason click). Alt+F4 and the taskbar's Close window also
   bring the dialog. Wait: nothing changes. `kill -CONT <pid>`: within 5 s
   (first commit or the recheck) the veil goes and an open dialog closes.
   STOP again, then "Close the program": the window goes (SIGKILL after 3 s,
   a stopped process ignores SIGTERM). "Close and reopen": a fresh Terminal.
3. **kite-apphost**: open Files, Text Editor and Settings; stop the host
   (`pgrep -f kite-apphost`). Clicking into any of them marks all three; the
   dialog says "Files is not responding … Text Editor and Settings will close
   too …". Close and reopen: all three go, Files comes back alone. The
   session log (`~/.cache/kite/shell.log`) has no stacks for a STOPped host
   (it cannot run its handler); for a real hang (a busy loop) it does.
4. **Xwayland**: start an X11 app that answers `_NET_WM_PING` (`xterm`, or
   `GDK_BACKEND=x11 gnome-calculator` if installed), stop it: the mark comes
   after 10 s. An X11 app without `_NET_WM_PING` is never marked.
5. **Light, dark, mixed**: the veil white in light, black in dark and mixed;
   the pill follows Task view's labels. With reduce motion on, no fade.
6. **Nothing while idle**: with nothing marked, `kite-wf call kite-hang/state`
   is empty and `perf top`/`powertop` show no wakeups from Wayfire caused by
   it.

## Battery

Nothing runs while nothing happens: no timer, no polling. Per click or key: a
set lookup, and at most one ping message per program every 2 s (one wlroots
timer per waiting ping). While a window is marked: one commit listener on it,
one 5 s timer for all marked windows, 150 ms of frames for the fade; the veil
is drawn only where the window is redrawn anyway. The shell: one IPC socket,
silent until something stops responding; Task Manager adds one IPC call per
refresh while open. Measured: only by reading the code; the device can tell.

## Decisions made without the owner

- Recovery is also detected by the 5 s recheck finding the last ping
  answered (wlroots clears `ping_serial` / `pinging` on an answer), not only
  by a commit: an idle app that recovers may draw nothing.
- A close attempt (Alt+F4, the taskbar) on a window not yet known to be hung
  pings it; if that ping times out within 15 s the dialog comes by itself.
- Extra event state `gone` (a marked window went away) so the shell can
  forget it and close a dialog left without windows.
- Mixed mode uses the dark veil, as every other compositor surface does in
  mixed mode (README "Dark and mixed mode"); the scheme is read from
  `[kite-overview] pill_color`, so kite-shell-config needs no new colours.
- Clicks are dropped only on the app's own surfaces and without modifiers:
  kite-decor's title bar still drags and its close button asks; Super+drag
  still moves the window. Keys are dropped after Wayfire's bindings, so
  Alt+Tab, Super and the shell's keys still work.
- Touches into a marked window are dropped and ask for the dialog, as
  clicks are.
- SIGUSR2 only to processes that catch it and run from /usr/lib/kite/: for
  others it would be fatal or mean something else.
- X11: `_NET_WM_PING` read from wlroots' private XWM struct (layout of 0.18.x,
  checked against two public fields at run time) rather than opening an X
  connection, which could block the compositor or start a lazy Xwayland.
- The dialog lists the three choices one under another, full width, the
  default (Wait) in the accent and focused, with the app's 40 px icon as in
  the polkit prompt. No Close buttons when the pid is unknown; no Close and
  reopen without a desktop file.
- Task Manager shows the state as " (Not responding)" after the row's name
  (the same words as the title bars) rather than a new Status column.
- kite-wayfire version 0.5.12.
