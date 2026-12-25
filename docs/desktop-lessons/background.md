# Apps in the background: lessons for the desktop

From the phone's app life cycle (`docs/BACKGROUND.md`), 25 December 2026. Checked against kite-os 96f97e38. "Seen" means in
the test machine of `.github/workflows/life.yml` (Debian 13, systemd 257, Wayfire); nothing was measured on a laptop. Best first.

## 1. A browser tab that runs out of memory takes the whole browser with it
- **What.** When the kernel ends one process of an app for want of memory, systemd ends the rest of it. Someone with
  thirty tabs loses all instead of one.
- **Evidence.** Default of systemd scopes since version 253 (`OOMPolicy=stop`). Seen: with `continue` the app lives on when the kernel ends one
  of its processes.
- **In kite-os today.** `StartTransientUnit` in `packages/kite-shell/usr/lib/kite/shell/kiteshell/appscope.py` and `kite-run-app` set no
  `OOMPolicy`. (earlyoom is not concerned: systemd acts only on the kernel's kills.)
- **Change.** kite-shell, small: one property in both places, done in this repository. Two tests name the arguments.
- **How to check it.** `systemctl --user show -p OOMPolicy app-kite-brave*.scope`; end a tab's process with `echo f > /proc/sysrq-trigger` on a full machine.

## 2. Files does not keep the computer awake while it copies
- **What.** A long copy on battery stops when the computer sleeps for being idle.
- **Evidence.** Read in the source: `org.kiteos.Power1.StayAwake` exists and nothing in `packages/` calls it but tests.
- **In kite-os today.** `kitefiles/jobs.py` runs its jobs without a hold; App Centre and Backup neither.
- **Change.** kite-shell, small: `kiteapps.awake.Work` (here in use by Files), without the check for a phone.
- **How to check it.** Copy a large file, Settings, Battery: "Keeping the computer awake" names Files; gone afterwards.

## 3. Pausing apps on battery (put aside on 21 December, lessons 3 and 4 of the old plan)
- **What the work showed.** It can be done without harm: the freezer is exact and quick, and the
  cases where somebody waits for a paused app are a finite list, each with an answer (table in `BACKGROUND.md`). The 21 December
  worry, that something hangs, is right for the naive way: with the freezer alone, a call over D-Bus, a paste, a second start of
  Brave and closing the window would all wait for an app that cannot answer, and an app paused for days would be thrown
  out by the compositor (a socket takes 278 unread messages, tried).
- **Still not for every app on a laptop.** A laptop's windows are smaller and side by side; what is covered often still
  works for somebody: a build in an editor, a call, a page that reloads, a chat that should ring at once. On a phone the answer is
  a setting per app and a list in the shade. On a laptop people would have to learn that.
- **What would be worth it: Brave in Battery saver only.** Minimised, or covered for five minutes, silent, no transfer.
  It is the app that wakes the processor most (timers of every tab); its own throttling already takes part of that.
  **Measure before building:** `powertop` with the usual tabs, minimised, against the same with `cgroup.freeze` written by hand
  (`echo 1` into `cgroup.freeze` of `app.slice/app-org.chromium.Chromium-*.scope`: Brave moves itself there, `app-kite-brave…` holds only the script that started it). Under 0.3 W
  of difference it is not worth the risk: no.
- **Change if so.** kitelife as it is, with another rule in `policy.py`; kite-rest and the line in kite-hang. Medium. Web apps
  (WhatsApp) share Brave's process and would fall silent with it: must be excluded while one is open.

## 4. Freeze the computer's apps under memory pressure instead of thrashing
- **What.** When a 4 GB laptop starts to stand still, the apps that are out of sight are the ones that keep pulling their
  pages back in. Pausing them for a minute lets the one in front finish.
- **Evidence.** Expected. The parts exist here: the kernel's report of pressure (no polling, no rights needed for a
  2 s window), order by last use.
- **In kite-os today.** earlyoom (`packages/kite-system/usr/lib/systemd/system/earlyoom.service.d/kite.conf`) looks once a second and acts only
  when memory and swap are nearly gone; it picks the biggest, not the one that nobody has used since morning.
- **Change.** First step, small: kite-powerd raises the out-of-memory score of apps by how long they have been out
  of sight (`policy.oom_scores`), so that earlyoom and the kernel choose better. Second, medium: the pressure report in place of earlyoom's
  timer. One trap: `SIGTERM` does nothing to a frozen process; use `cgroup.kill`.
- **How to check it.** On the Chromebook: fill memory with tabs, time a click in Files, with and without.

## 5. A connection to the compositor that was cut off stays cut off
- **What.** Wayfire waits for no reader of its IPC socket: when the socket is full (some 200 kB, a few hundred events), the rest is thrown
  away, now and then in the middle of a message. `wf.Watch` then closes, without a word, and nobody opens it again: Task view, the taskbar's covering, sticky
  keys or the "Not responding" watch hear nothing until the next sign-in.
- **Evidence.** Read in Wayfire 0.9 (`plugins/ipc/ipc.cpp`, `send_json`). A reader stopped in the test machine missed events and kept its connection
  (`test_cut_off`: state has to be read anew, not added up from events); the cut itself is tested on a socket (`tests/life/test_service.py`).
  On a laptop it needs a program that stands still for seconds: swapping, a sleep.
- **In kite-os today.** `kiteshell/wf.py`, `Watch._ready`: closes and returns.
- **Change.** Small: `on_close` as here, and each user opens a new one after a second and looks at the state anew. And `_receive` must not believe any length it
  reads: after a cut the four bytes are text (here: at most 32 MB, or the watch ends).

## 6. A minimised video keeps the screen on
- **What.** The protocol says that who keeps the screen on counts while its window can be seen. Wayfire counts them all, also minimised or on another desktop.
- **Evidence.** Read in Wayfire 0.9 (`src/core/core.cpp`, `wlr_idle_inhibitor_t`); the phone's test machine shows the difference (`phone_keeps_screen_on`).
- **Change.** Medium: `kite-rest` here takes the entries over (`take_over`); on a laptop "seen" means not minimised and on a desktop that is shown. A film that was minimised to listen on
  still plays sound, which holds off sleep by itself. Worth it on battery: a forgotten tab otherwise keeps a screen on for good.

## Looked at and left out
- systemd's `FreezeUnit`: works for the user's own scopes, but costs a call to the manager; the file does the same in one write.
- systemd-oomd: looks every second (every 0.15 s for swap) and cannot be told which app was used last.
