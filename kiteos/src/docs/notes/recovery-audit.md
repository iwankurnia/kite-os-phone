# Recovery audit: something goes wrong, no hard reset (2026-12-07)

Owner's request: "I want the user to have something to do when something goes
wrong, without force-restarting the device." Read-only audit of v2.x (code +
the Fujitsu running 2.0.15). Every gap below was checked in the code or on the
device; file references are under `packages/` unless noted.

## What already works

| Something goes wrong | What the user does | What happens |
|---|---|---|
| An app hangs | Click into it, its close button, Alt+F4, the taskbar's Close | Not responding veil after 5 s (X11 10 s); Wait / Close / Close and reopen. **Tried on the Fujitsu 2026-12-07, all cases pass.** |
| Any app misbehaves | Ctrl+Shift+Esc (Task Manager), End task | SIGTERM, SIGKILL after 3 s |
| The shell crashes (non-zero exit, signal, OOM kill) | Nothing | `kite-shell/usr/lib/kite/shell/kite-shell-guard` starts it again: 3 at once per minute, then 10–60 s back-off, crash stacks in `~/.cache/kite/shell-crash.log` |
| The lock screen dies while locked | Nothing | `kite-lock` watcher starts it again (0.5–1.5 s), the compositor keeps the screen covered meanwhile |
| The on-screen keyboard dies | Nothing | The shell starts it again (3 per minute); the keyboard grab drops so keys flow |
| Wayfire crashes | Sign in again | greetd shows the login screen (all open windows are lost) |
| The login screen breaks | The greeter's Restart card | Restart / Sleep / Shut down are always in its corner |
| Memory runs out | Nothing | earlyoom ends the biggest Brave / office process, never the desktop |
| Sound helpers die | Nothing | kite-speaker / kite-mic / kite-headphones: Restart=on-failure |
| Black screen, login loop | Text console (Ctrl+Alt+top-row 2 on the Chromebook), commands in `docs/TROUBLESHOOTING.md` | Manual repair |
| Keys that work without the shell | Ctrl+Alt+T Terminal, Super+L lock, Alt+Tab | Separate processes started by Wayfire |

## Gaps (likelihood × harm, worst first)

1. **A hung shell has no way out.** The shell is one GTK process holding the
   taskbar, Start, the power menu, sign-out, notifications and the polkit agent.
   - The guard reacts only to the process ending (`kite-shell-guard` `wait`),
     never to a hang.
   - kite-hang watches app windows only, not the shell's layer surfaces.
   - Task Manager refuses to end it (`kite-tasks:72` `DESKTOP_SHELL`, `:1317`).
   - `kite-shell-action restart` asks the shell itself over D-Bus, so a stuck
     shell cannot answer.
   - Start, Restart and Sign out live inside the stuck shell. The only way out is
     Ctrl+Alt+T and a kill command, which is written down nowhere.
2. **Ending the shell by hand removes it for the rest of the session.** SIGTERM
   makes it quit cleanly (`app.py` `on_signal` → `quit()` → status 0), and the
   guard treats status 0 as "stop for good" (`kite-shell-guard`:
   `[ "$status" -eq 0 ] && exit 0`). So the obvious fix for gap 1
   (`kill <shell>`) leaves no taskbar until the next sign-in.
3. **The lock screen can leave the user locked out.** The watcher's restart
   counter (`kite-lock` `RESTARTS = 5`) is never reset within one lock, so five
   crashes spread over hours end in a covered screen with no password field. A
   hung (not dead) lock screen is never restarted, because the watcher only
   waits for it to exit. The way out today is a text console and killing the
   session, which loses all open work.
4. **The power button powers off at once when the shell is gone.** The shell
   holds logind's power-key inhibitor to show its menu. Without the shell,
   logind's default applies: immediate power-off, no confirmation, unsaved work
   lost (`kite-system/.../logind.conf.d/60-kite.conf` sets lid keys only).
5. **Memory pressure freezes the desktop before anything is ended.**
   - earlyoom acts only when RAM is under 4 % AND swap is under its floor
     (live: `-s 74`, so more than 2.6 GB already swapped on the Fujitsu).
   - Thrashing starts well before that.
   - No desktop protection is shipped: no MemoryLow/MemoryHigh/ManagedOOM
     anywhere in packages/. The 1.x `kite-ui-protect` was never ported, though
     `docs/HANDOFF.md:265-280` still describes it.
   - earlyoom has never been tested under real pressure
     (`docs/AUDIT-desktop2.md:337`).
6. **A failed update has no repair.** `kite-update` only moves forward. It
   never runs `dpkg --configure -a` / `apt-get -f install`, and there is no way
   back to the previous release. A power cut mid-install can leave no desktop.
7. **No kernel safety net.** `kernel.sysrq` is Debian's 438: sync,
   remount-ro and reboot work, but the "end the memory hog" key (Alt+SysRq+F)
   and REISUB's E/I steps are off. There is no hardware watchdog
   (`RuntimeWatchdogUSec=0`) and no `kernel.panic` (a panic stays on screen).
   Nothing documents SysRq.
8. **No repair buttons.** Settings and Quick settings have no Restart Wi-Fi,
   Restart sound, Reset Bluetooth, Restart desktop or Repair updates. The fixes
   in TROUBLESHOOTING.md are terminal commands.
9. **A full disk** gets no warning and no cleanup help; a full /home can stop
   sign-in (the session writes its log and config there).
10. **Smaller ones:**
    - **kite-idle** (swayidle) is not supervised: if it dies, idle lock and sleep
      silently stop.
    - **The shell has no crash-loop cap or message**: up to 60 s of bare screen.
    - **Text console for other machines:** `docs/TROUBLESHOOTING.md` gives the
      console key for the Chromebook only.
    - **Hidden GRUB:** 1 s timeout, and it doesn't show itself after a failed
      boot.
    - **Close and reopen** brings back only the clicked app, not the ones closed
      with it (open question to the owner).

## Proposed fixes

### Tier 1: always a way out of a stuck desktop (gaps 1–4)

- **A. Ctrl+Alt+Del safety screen.**
  - A full-screen card drawn by its own small process, started by a Wayfire key
    binding, so it works while the shell is stuck.
  - Buttons: Task Manager, Restart the desktop, Lock, Sign out, Restart, Shut
    down, Cancel.
  - Ctrl+Alt+Backspace already maps to Ctrl+Alt+Delete on the Chromebook
    (keyd).
  - It costs nothing until pressed.
- **B. Restart the desktop that always works.** Ask the shell to restart
  (2 s timeout), else SIGKILL it; the guard brings it back. Offered on the
  safety screen and as a Task Manager action on the shell's row.
- **C. Guard fix.** Start the shell again after any exit while the compositor
  is alive (a deliberate quit marks itself first). Show a "The desktop stopped
  and was started again" notification after a crash, and a message after
  repeated crashes.
- **D. Lock screen that never strands the user.** Reset the restart count
  after 60 s of steady running, and keep trying with a back-off instead of
  giving up. Hang check: the lock screen answers a ping on its watcher pipe
  only when asked: on a key press or click while locked, no timer.
- **E. Power key without the shell.** `HandlePowerKey=suspend` (a press
  without the shell sleeps, nothing is lost) and
  `HandlePowerKeyLongPress=poweroff`. The shell's inhibitor keeps the menu as
  today.

### Tier 2: system safety (gaps 5–8)

- **F. Memory:**
  - Protect the compositor, shell, lock and sound with a cgroup memory floor
    (MemoryLow on their units/scopes).
  - Let earlyoom act on memory pressure sooner.
  - Measure under real pressure on the Fujitsu.
- **G. SysRq:** `kernel.sysrq = 502` (adds the end-a-process group: Alt+SysRq+F
  ends the memory hog, full REISUB), documented with the Chromebook key.
- **H. kite-update repair:** `dpkg --configure -a` and `apt-get -f install`
  before and after, keep the previous release's packages for
  `kite-update --previous`, and a Repair button in Settings.
- **I. Settings > Troubleshoot:**
  - Restart Wi-Fi (polkit).
  - Restart sound (user services, no password).
  - Reset Bluetooth.
  - Restart the desktop.
  - Repair updates.
  - A link to the safety screen keys.

### Tier 3: polish (gaps 9–10)

- **J. Low disk warning:** at sign-in and when a write fails for lack of
  space, with Files' Clean up.
- **K.** Supervise kite-idle the way the shell is supervised.
- **L.** Show GRUB after a failed boot. Hardware watchdog
  (RuntimeWatchdogSec=30: two wake-ups a minute, measure on battery first).
- **M.** Text-console instructions for every machine in TROUBLESHOOTING.md.

## Battery

- Tier 1 adds nothing while nothing is wrong: a key binding, an exit status
  check, and a lock-screen ping only on input while locked.
- Of tier 2, only F's pressure monitoring runs all the time (earlyoom already
  polls; PSI triggers are event-driven).
- L's watchdog is the one new periodic wake-up.
