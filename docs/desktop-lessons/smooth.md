# From making the phone's movements even (`wip/smooth`, 27 December 2026)

## 1. The computer is asked to lock and stays open
**Rank for RANKED.md: "Do these first".**
- **What:** when the lock screen's program ends by a fault, or hangs, in the second before it has locked, nothing tries again: the screen stays open, with a line in `lock.log`. And "covered" is said
  two seconds after the compositor's "locked", drawn or not: with a compositor that has no time then, a laptop goes to sleep with the desktop on its screen, and shows it on waking.
- **Evidence:** proved in a container: `kite-lock --screen` killed before it had locked, the desktop was open afterwards (`tests/mobile/together/lock_busy.py`). How often it happens by itself is not known; a crash
  of GTK as it starts, or memory that has run out, is enough.
- **In kite-os today:** the same `kite-lock` (`next_step`: "it never covered the screen: nothing to keep up") and the same `kitelock/covered.py`.
- **Change:** small, package kite-shell: `next_step`, `FIRST`, `FIRST_WAIT`, `WAIT` in `kite-lock`; `Patience` in `covered.py`; both as they are here. A compositor without the lock protocol, or one that
  refuses, is not tried again, as before.
- **How to check:** `pkill -KILL -f 'kite-lock --screen'` within half a second of Super+L; and `test_recovery.py`, `test_lock_covered.py`.

## 2. Wayfire's socket forgets words
- **What:** a program that does not read for a moment loses the rest of a message, and takes every later one for something else. On a laptop: the taskbar's windows, Task view, kite-powerd.
- **Evidence:** 1,500 questions asked at once, read a second later: the answers break off (`tests/film/listeners.py`); with the patch all are there. `wf.Watch` opens a new connection since 2026.12.18, which hides it.
- **In kite-os today:** Wayfire 0.9's own `plugins/ipc/ipc.cpp`, not patched.
- **Change:** `patches/wayfire/25-ipc-waits-for-slow-readers.patch` as it is, with the next revision of kite-wayfire. What waits is bounded (4 MB for a client, then it is cut off).

## 3. The first movement after a sign-in stutters
- **What:** the graphics driver makes the chip's code for a drawing program when it is first used. Mesa keeps it in `~/.cache/mesa_shader_cache` for the next sign-in, but not over an update of Mesa.
- **Evidence:** measured with software drawing: the first Task view 190 ms late without the kept code, 1 ms with it. On Intel chips the driver makes nearly all of it when the plug-in starts: 13 ms in all.
- **In kite-os today:** kite-overview, kite-animate and kite-decor draw with Wayfire's own programs and two of kite-overview's.
- **Change:** worth it only for virtual machines and old chips; `kite-motion-rehearsal.hpp` shows how, under kite-cover's picture.

## 4. A box that paints nothing has everything in it painted again
- **What:** GTK repaints all of a container that gets another height. In a scrolled page that is the whole page: Start's search on the phone painted the whole screen twice for each letter.
- **Change:** `set_redraw_on_allocate(False)` on boxes without a ground of their own, where rows come and go: Start's results, the notification list, App Centre. A line each; check that nothing stays behind where a
  row has gone.
