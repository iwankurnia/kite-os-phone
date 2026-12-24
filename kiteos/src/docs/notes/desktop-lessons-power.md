# One power policy daemon, one keep-alive API, shared check-ins (desktop lessons 5, 2, 1)

Built 2026-12-21 on branch `wip/desktop-power` (kite-shell; nothing in kite-system).
Not yet installed on a real session: everything below was run against a private
headless Wayfire 0.9, private D-Bus buses and stand-ins (see "Tested").

## What was built

**kite-powerd** (`/usr/lib/kite/shell/kite-powerd`, work in `kiteshell/powerd.py`): one
resident, event-driven user-session daemon (Python, Gio/GLib, no GTK) that owns what
happens when nobody is there. It replaces `kite-idle` (sh that became swayidle),
`kite-idle-guard` (its restarter) and the screen-off half of `kiteshell/power.py`.

- **The timeline is one state machine**, `kiteshell/powerpolicy.py` (pure, no GLib):
  active → dimmed (battery only) → locked → screen off → asleep, from the moment the
  compositor says the seat is idle. Events: idle / back (compositor), charger and lid
  (UPower), lock screen up / down (the bus name `org.kiteos.Lock`), PrepareForSleep and
  the session's Lock signal (logind), the power mode (`/run/kite/power`) and
  `~/.config/kite/idle.conf` (file monitors), holds from apps. Actions come back as a
  list the glue carries out (dim, undim, lock, sleep, lock-before-sleep, dpms, watch,
  inhibit, timer, state).
- **Behaviour and defaults unchanged** (rules still in `kiteshell/idlepolicy.py`): dim to
  30 % after 120 s on battery only; lock after `LOCK_AFTER` (600 s, 300 s in Battery saver
  and Balanced); sleep after 1800 s on battery / never plugged in, hibernate where logind
  says CanHibernate=yes, else suspend; no sleep while a logind idle/sleep block inhibitor
  or a playing MPRIS player holds it; live session (`boot=live`): only the dim, never a
  lock (idle, before sleep or on logind's request) and never an idle sleep; idle.conf keys
  and the Settings controls are the same. The dim keeps using `$XDG_RUNTIME_DIR/kite-idle-dim`
  (same format), so autobright needed no change: the file is the cheapest event source it
  already watches (inotify), and it lets a restarted daemon undim.
- **Timing bugs fixed** (swayidle's timeouts were fixed at sign-in and each fired once per
  idle stretch): pulling the charger out after a long idle now sleeps the computer (after
  a 60 s grace, `GRACE`); new times from Settings and a power-mode change count at once
  (the old lock default was decided at sign-in; it now follows the mode live); a sleep a
  playing player held off is tried again every 10 minutes while still idle (`RETRY`);
  plugging in or opening the lid undims; a computer woken without anyone touching it (a
  network or USB wake) goes back to sleep after its sleep time instead of staying up.
  The clock is CLOCK_MONOTONIC, so time asleep never counts as idle.
- **Idle detection: ext-idle-notify-v1 spoken directly** (`kiteshell/idlewl.py`,
  libwayland-client through ctypes, the pattern of `kiteapps/awake.py`), not swayidle as a
  sensor child. Why: the daemon needs its own Wayland connection anyway for KeepScreenOn
  (an idle inhibitor is the only thing that stops both Wayfire's own screen-off timer and
  its idle notifications; swayidle cannot hold one); one notification at the first stage
  plus the machine's own deadlines lets times change live without restarting a child;
  one process instead of three; the inhibitor dies with the connection, so a crashed
  daemon can never keep the screen on. Checked in Wayfire 0.9's source
  (`src/core/core.cpp`, `src/core/idle.cpp`): every `zwp_idle_inhibitor_v1` counts whatever
  its surface shows, and `wlr_idle_notifier_v1_set_inhibited` resumes the notification —
  and then live in a headless Wayfire 0.9 (idled, resumed on input, nothing while
  inhibited, idled again after).
- **Screen off stays Wayfire's** (`[idle] dpms_timeout` as the executor): the daemon only
  writes the time for the power source in force when idle.conf keeps one per source (what
  power.py did, now without a write when nothing changed). No daemon fault can keep the
  screen on: only a held inhibitor stops Wayfire's timer, and that lives exactly as long
  as the daemon's connection. The kite-power-key plug-in is still used only by the power
  button (power.py, unchanged).
- **Lock before sleep**: a logind `sleep` inhibitor in **delay** mode (never block; there is
  no block inhibitor on shutdown or sleep anywhere in the daemon). PrepareForSleep(true)
  starts kite-lock, which returns once the lock screen reached every display or 2 s after
  "locked" for a display that is off (`kitelock/covered.py`, unchanged); the delay is let
  go then, or at InhibitDelayMaxUSec − 0.5 s at the latest. Taken again on waking.
  logind's Lock signal for this session (`loginctl lock-session`) starts kite-lock.
- **Crash safety**: `kite-powerd` is its own guard: it forks the daemon and starts it again
  after a crash with kite-idle-guard's exact rules (at once three times a minute, then
  10/20/40/60 s; left stopped after 8 instant failures; stops on SIGTERM/INT/HUP, status 0
  = the compositor has gone, status 3 = another daemon runs, or the compositor's lock file
  is free). Crashes and the daemon's Python stack (faulthandler) go to
  `~/.cache/kite/shell-crash.log`. The guard imports no GLib (it forks).
- **Settings applies live**: the daemon watches idle.conf; Settings also calls
  `org.kiteos.Power1.Reload` (`kitesettings/util.restart_idle`). In a session that began
  before the update (old swayidle still running), Settings ends swayidle and starts
  kite-powerd through `kite-run-app --desktop`, as it did for the old guard.

**After the independent reviews** (2026-12-21, two rounds; the second round's decisions
were the coordinator's):

- *Connect to the compositor first.* kite-powerd connects before taking any bus name; the
  first roundtrip has a 5 s limit (wl_display.sync, prepare_read + poll). Compositor gone →
  status 0; there but not answering → status 4, which the guard waits for (10, 20, 40, at
  most 60 s, for as long as it is the same compositor) without counting it as a crash. A
  connection that breaks while running → 1 (compositor there) or 0.
- *The guard belongs to its compositor.* It records the compositor's id (socket path, inode,
  ctime: `idlepolicy.compositor_id`) when it starts and passes it to the daemon
  (`KITE_POWERD_COMPOSITOR`); a socket that is gone or another one (a new session on the same
  name) means "gone": no restart, and a daemon that finds another id ends at once. Before any
  restart the guard waits 1.5 s and looks again.
- *Takeover.* A daemon with its compositor requests the names with ALLOW_REPLACEMENT |
  REPLACE_EXISTING | DO_NOT_QUEUE, so it replaces one left over from an ended session (which
  ends on NameLost, status 3, and from that moment acts on nothing: no timer, no stage). A
  daemon without a compositor (keep-alive only) uses ALLOW_REPLACEMENT | DO_NOT_QUEUE and never
  replaces. A RequestName error is status 1, not 3.
- *The delay before sleep* is released only for the sleep it was held for (a generation
  counter and the fd held then) and only while still preparing to sleep, so a late kite-lock
  cannot close the delay taken again on waking. Backstop: min(InhibitDelayMaxUSec − 0.5 s,
  15 s), at least 1 s (`powerd.backstop_ms`). One child watch per kite-lock process.
- *No idle stretch is carried over a restart* (coordinator's decision): the timeline starts at
  "active"; a dim left by the old daemon is put back. A lock up to LOCK_AFTER late after a rare
  crash is the accepted cost.
- *Holds over a restart, within 30 s only.* `$XDG_RUNTIME_DIR/kite/powerd-holds.json` carries
  `boot_id` and `saved_at` (CLOCK_MONOTONIC); holds come back only in the same boot, at most
  30 s after they were saved, for callers still on the bus, with their cookies. Portal holds
  are not restored (the portal's request objects are its own). `holds_changed` runs once
  after all are restored. Parsing is strict (`keepalive.parse_saved`: types, finite numbers —
  json reads NaN/Infinity — kinds, senders); any problem: logged, file removed, no holds, the
  daemon carries on. The file is removed on a clean end (status 0) and when the guard gives up,
  and kept after status 1 for the restart. The guard also gives up after 10 crashes an hour.
- *WakeAt validated* (seconds, at most a year ahead, window at most a week; the hold kept only
  once its job exists); check-in timers at most a day ahead; every error in a D-Bus call is
  answered.
- *Portal holds all or none*, at most 32 per app behind the one sender (256 per sender).
- *A first-stage change while idle* keeps the stretch (the new notification is made at the
  next "back"); UPower's first answer corrects the /sys guess without the 60 s grace.
- *Give-up undims*: the guard puts a dimmed screen back and removes kite-idle-dim.

**Keep-alive API** (same daemon, session bus):

- `org.kiteos.Power1`, `/org/kiteos/Power1`: `KeepScreenOn(s app_id, s reason) -> u`,
  `StayAwake(s, s) -> u`, `WakeAt(s app_id, t unix_time, u window_s, s reason) -> u` (signal
  `Wake(u)` sent to the caller at the first shared check-in at or after the time, within
  the window; if the time passed while asleep, on waking), `Release(u)`,
  `ListHolders() -> a(ussst)` (cookie, kind, app id, reason, due or 0), `Reload()`;
  properties `State` (active, dimmed, locked, screen-off, asleep), `Holders`, `OnBattery`,
  `Plan` (a{si}), all with PropertiesChanged. Names kept exactly as the casting session
  needs them (`KeepScreenOn`, `Release`, ScreenSaver `Inhibit`/`UnInhibit`).
- **WakeAt does not wake a sleeping computer**: an RTC alarm (`/sys/class/rtc/rtc0/wakealarm`
  or a timerfd with CLOCK_REALTIME_ALARM) needs root or CAP_WAKE_ALARM, which a user
  daemon does not have. It fires on the shared grid while awake, and at once on waking if
  its time passed meanwhile.
- Every hold belongs to the caller's bus connection (a per-name watch, not a match on all
  NameOwnerChanged) and is dropped when that goes. KeepScreenOn and StayAwake are mirrored
  as logind `idle` inhibitors in block mode under the app's name (`systemd-inhibit --list`
  shows them; block on idle does not stop Restart); KeepScreenOn also holds the daemon's
  Wayland idle inhibitor. At most 64 holds per connection.
- `org.freedesktop.ScreenSaver` on `/org/freedesktop/ScreenSaver` and `/ScreenSaver`:
  `Inhibit(s,s)->u` = KeepScreenOn, `UnInhibit(u)` = Release; `GetActive` (= locked),
  `GetActiveTime` (0), `SimulateUserActivity` (nothing: only the compositor knows of
  input), `Lock` (kite-lock), signal `ActiveChanged`. Taken only if free.
- **Portal back end** `org.freedesktop.impl.portal.Inhibit` (bus name
  `org.freedesktop.impl.portal.desktop.kitepower`, `portals/kite-power.portal`,
  `kiteos-portals.conf`: `Inhibit=kite-power;gtk`): flag 8 → KeepScreenOn, 4 → a `suspend`
  hold (no idle sleep, plus a logind `sleep` inhibitor in **block-weak** mode, which
  systemd 257 has; dropped quietly on a logind without it), 1/2 accepted and ignored.
  The Request object is exported at the handle and Close drops the holds; the frontend
  closes it when the app goes. CreateMonitor exports a Session (Close, Closed, version 1)
  and sends StateChanged (`screensaver-active` = locked, `session-state` 1). Read from
  xdg-desktop-portal 1.20's `data/org.freedesktop.impl.portal.{Inhibit,Request,Session}.xml`;
  xdg-desktop-portal 1.20.3 picks the first configured back end whose .portal file exists
  (`src/xdp-portal-impl.c`), it does not check that it runs: without kite-powerd, Inhibit
  fails, as GTK's back end would (it calls org.freedesktop.ScreenSaver, which is also
  kite-powerd).
- `kiteapps/awake.py` (Video, Camera): KeepScreenOn/Release first; the Wayland inhibitor +
  logind idle inhibitor of before only when kite-powerd does not answer (X11, broken session).
- **Settings > Battery**: a read-only card "Keeping the computer awake" under "Screen and
  sleep": one row per app and kind ("Keeps the screen on: Playing a video"), names from the
  app's .desktop entry where there is one; follows the Holders property live while the
  page is shown; hidden when empty. Logic in `kitesettings/power.awake_rows`.

**Shared check-ins**: `kiteshell/checkin.py`. A job gives its earliest time and a window;
its time moves to the next point of a wall-clock grid shared by all processes (multiples
of 900 s since the epoch; 3600 s in Battery saver), never past earliest + window. One
`timeout_add_seconds` per process for the nearest job; re-checked on logind's
PrepareForSleep(false) (GLib's monotonic timers stop during suspend), on Battery saver
changes and when the timer fires (a clock set back only re-arms). WakeAt uses the same grid.

Timer audit (`grep -rn timeout_add_seconds packages/kite-shell packages/kite-phone`):

| Timer | Decision |
|---|---|
| backup.py: 120 s after sign-in, 30 s after waking | **converted**: `checkin.after(…, 900)`, a background job nobody waits for |
| phonelink.py: phone status every 30 s (5 s while streaming) | left: shown on the taskbar, not several minutes |
| wallpaper.py: slideshow every N minutes | left: user-visible |
| wallpaper.py: lock picture 60 s after start, 3 s after a change | left: the lock screen may need it within minutes (lock can be 60 s) |
| btconnect.py: connection rounds | left: latency-sensitive (devices connecting) |
| indexer.py: 30 s start delay; updates.py: 20 s | left: one-shot start staggers, short |
| quick.py PhoneCard EVERY 15 s | left: only while quick settings is open (and edited by the cast session) |
| kite-phone: ping 120 s, status 15 s, extras retries 30 s | left: only while a window is open / retries |
| hotspot.py, tray.py, oskclick.py, scan.py | left: seconds, tied to what is on screen |

## Files

Added: `packages/kite-shell/usr/lib/kite/shell/kite-powerd`,
`kiteshell/{powerd,powerpolicy,idlewl,keepalive,checkin}.py`,
`usr/share/xdg-desktop-portal/portals/kite-power.portal`,
`tests/shell/{test_powerpolicy,test_keepalive,test_checkin,test_powerd_bus,test_powerd_session,test_idlewl_wayfire}.py`,
`tests/shell/data/fake-logind-upower.py`, this file.

Deleted: `packages/kite-shell/usr/lib/kite/shell/kite-idle`, `kite-idle-guard`.

Kept as a compatibility helper: `kite-idle-sleep` (only the docstring changed). A session
that was running when kite-shell is updated keeps its old swayidle until the next sign-in,
and that swayidle runs `kite-idle-sleep dim/undim/sleep`; without it that session would
neither dim nor sleep. Nothing new calls it; remove it in a release after 2027-02.

Changed: `kite-autostart` (starts kite-powerd), `kiteshell/power.py` (dpms per source
removed; `screen_off_for` delegates to idlepolicy), `kiteshell/idlepolicy.py` (lock default,
screen-off rule, live flag, compositor check), `kiteshell/backup.py` (check-ins),
`kitesettings/util.py` (`restart_idle` → Reload, `power_daemon_call`), `kitesettings/power.py`
(awake rows), `kitesettings/pages/battery.py` (the card), `kiteapps/awake.py`,
`usr/bin/kite-tasks` (kite-powerd is part of the desktop), `kiteos-portals.conf`,
`wayfire.ini`, `kite-lock` / `usr/bin/kite-lock` / `kitelock/covered.py` (comments),
`docs/USING.md`, comments in `live/…/kite-install` and the vmtest awake service.
Tests updated: `test_lock_idle.py` (now `kite-powerd --print`), `test_recovery.py`
(guard, autostart, Settings, Task Manager), `test_sysgap_logic.py`, `test_settings_gaps.py`.

## For the coordinator

- **Version**: kite-shell needs a bump (2.1.72 → next; a minor bump such as 2.2.0 would
  mark the new daemon). kite-system untouched. No new Depends. `swayidle` in kite-shell's
  Depends is no longer used by new sessions; keep it for this release (the compat helper's
  sessions), drop it later. No maintainer-script migration: no state file moved
  (idle.conf, kite-idle-dim unchanged), the deleted files go with the package, and the
  session picks kite-powerd up at the next sign-in (or at once when Settings saves a time).
- **tests/vm/ci-vm-test.sh** (not edited, per the brief) still checks `kite-idle --print`
  and a running swayidle; both must change. Suggested lines (the `--status` output is
  `Plan: {'lock': 0, 'dim': 120, 'sleep_battery': 0, 'sleep_plugged': 0, 'screen_off': 0, 'live': 1, 'lock_before_sleep': 0}`):
  - line 253: `has "live: no lock and no sleep for being idle (nobody knows the live password; an install must not stop)" '/usr/lib/kite/shell/kite-powerd --status' "Plan: \{'lock': 0, 'dim': [0-9]+, 'sleep_battery': 0, 'sleep_plugged': 0, .*'live': 1, 'lock_before_sleep': 0\}"`
  - line 473: `has "installed: the screen locks after a while and before sleep (kite-powerd)" '/usr/lib/kite/shell/kite-powerd --status' "Plan: \{'lock': [1-9][0-9]*, .*'live': 0, 'lock_before_sleep': 1\}"`
  - optional: `has "installed: apps can keep the screen on (org.freedesktop.ScreenSaver)" 'busctl --user status org.freedesktop.ScreenSaver | grep -c "^Comm=kite-powerd"' '^1$'`
- **CI**: `test_powerd_bus.py` and `test_powerd_session.py` need `dbus-daemon` (skipped
  without), the real-portal test `/usr/libexec/xdg-desktop-portal`, and the Wayland parts
  `wayfire` plus a render node (skipped in the container). No new tool is required.
- **earlyoom**: kite-system's `--avoid` list does not name kite-powerd (nor did it name
  swayidle); the guard restarts it. Adding `kite-powerd` there is a kite-system change left out.

## Battery and memory cost

Measured in the headless rig (Fujitsu, Python 3.13): guard RSS 11 MB / PSS 5 MB, daemon
RSS 32 MB / PSS 17 MB (most of it GLib/Gio shared with the shell's libraries); 0 CPU ticks
over 10 s idle, 29 context switches from start to steady state. Before: an sh guard
(~1 MB) and swayidle (~2–3 MB). So about +18 MB PSS, measured, on every computer
including the 4 GB Chromebook; a shell guard instead of the Python one would save ~4 MB
if that matters. Wake-ups: none while someone uses the computer (the compositor sends one
event at the first stage); while idle, one GLib timer to the next stage (at most a handful
per idle stretch) and, with a held-off sleep, one every 10 minutes. The check-in scheduler
costs one timer per process only while jobs exist. Battery saver needs nothing extra: the
daemon does nothing on a timer of its own; check-ins move to the hour. Real-device battery
effect: only the device can tell (expected neutral to slightly better: fewer processes,
and the backup look joins the shared grid).

## Tested

No pytest on this machine, so the new and changed test files were run with a throwaway
runner (sandboxed HOME/XDG_*, no WAYLAND_DISPLAY, KITE_* overrides to stand-ins or
/nonexistent):
- test_powerpolicy, test_keepalive, test_checkin: 48 passed.
- test_lock_idle, test_powerd_bus (incl. the real xdg-desktop-portal 1.20.3 reaching the
  back end on a private bus): 24 passed.
- test_powerd_session: 8 passed, including the three with a private headless Wayfire 0.9
  (dim → lock → `systemctl suspend` stand-in, undim on input; no sleep under an idle block
  inhibitor; KeepScreenOn keeps dim and lock away), lock-before-sleep with the delay let go
  and taken again, logind Lock, holds mirrored and dropped with their connection, dpms per
  source, live session.
- test_idlewl_wayfire: 1 passed (headless Wayfire, `_WAYFIRE_SOCKET` private).
- After both review rounds: test_powerpolicy, test_keepalive, test_checkin, test_powerd_bus,
  test_powerd_session, test_idlewl_wayfire, test_lock_idle, test_sysgap_logic: 175 passed
  (incl. the headless-Wayfire ones); test_recovery kite-powerd parts: 13 passed;
  test_power_choices, test_battery_by_type: 44; test_settings_gaps idle parts: 5.
- test_recovery (guard, Backoff, autostart, Settings, Task Manager parts),
  test_sysgap_logic, test_power_choices, test_battery_by_type, test_settings_gaps (idle and
  button parts): passed. `py_compile` on every touched Python file; `sh -n` on the touched
  shell scripts. The full suite (`tests/run-all.sh`) was not run here (needs root and
  shellcheck).
- The owner's live session was not touched: no signal, no config write, no Wayfire IPC on
  his socket; his `/tmp/wayfire-wayland-1.socket` was checked after each rig run.

## Not exercised

- A real sign-in with kite-powerd started by kite-autostart, a real sleep/hibernate with the
  real kite-lock (covered timing), real UPower and logind, the real backlight, the lid.
- The Settings card on screen (logic tested; the GTK part only compiled).
- Video/Camera through KeepScreenOn on screen (the D-Bus call is the one the tests make).
- Firefox/Chromium/Flatpak apps through ScreenSaver/portal in a real session.
- An upgrade in a running session (the compat helper path) and the Settings fallback that
  starts kite-powerd in place of the old swayidle (unit-tested only).
- X11: kite-autostart is Wayfire's, so nothing starts kite-powerd there; awake.py falls back.
