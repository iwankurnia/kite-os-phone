# The full audit (runs last, after every work package has reported)

Owner, 2026-12-01: "at the end I want you run Audit on the entire ui/ux
things", "on end to end test later make sure everything work, audit ui/ux make
sure everything fluid and unidesign", "run full audit at the end".

## Shape of it

Run by the main session as orchestrator; every reviewer is an Opus sub-agent
that did NOT build the part it reviews, with its own rig container and the
laptop stand-ins (`tests/rig/in/rig-laptop`). Reviewers report findings; they
do not fix. Fix agents follow, then the reviewers' screens are looked at again.

1. **Build from the branch as an install would**: `scripts/build-packages.sh`
   and `scripts/build-compositor.sh` in a clean `debian:trixie` container,
   install all .debs together, boot it with systemd (as package H1 did),
   log in through greetd as a NEW user. Every reviewer starts from this
   installed state, not from `rig-sync` of the source tree.
2. **End-to-end walk** (one reviewer): every step in DESKTOP2.md's "end-to-end
   test" paragraph, plus: first login, lock and unlock, Files copy with a
   conflict, a screenshot, wallpaper and accent change, Wi-Fi connect and
   Bluetooth pair against the stand-ins, Task view search and a second
   desktop, Alt+Tab, hover previews, desktop icons and both right-click
   menus, every Settings page touched once, every app opened, log out and
   back in, upgrade path from 1.x (H1's test) re-run. Pass or fail per step,
   with a screenshot per failure.
2b. **Nothing lost, everything at least as good** (owner: "in audit make
   sure everything is work as before and better"). One reviewer builds an
   inventory of EVERY user-facing feature KiteOS 1.5.x had on XFCE, from
   `docs/HANDOFF.md`, `docs/USING.md` at tag `v1.5.16` (`git show
   v1.5.16:docs/USING.md`), the 1.x package trees (`git show
   v1.5.16:packages/...`) and the release notes, and checks each on the new
   desktop: same, better, worse, or missing. At least: battery saver /
   balanced / performance and the slider, charge limit, panel self refresh,
   idle devices, sleep cost record, hibernation and the lid, Secure Boot
   handling, kite-update, kite-drivers, App Centre with the external-disk
   choice and the .deb handler, kite-storage, Brave's hardware video wrapper
   and policy, accent colour from the wallpaper (desktop, lock and login),
   vivid colours (kite-vivid: known gap on Wayland), wallpapers and login
   backgrounds, avatars and Your account, Start (arrangement, folders,
   recent, drag to arrange, search), Alt+Tab, Task view, three-finger
   gestures, the window guard (now kite-place), the desktop kept in memory
   under pressure (known gap), the taskbar pop-up with previews and hover
   peek, web apps on their own taskbar buttons, "New window" first in the
   menu, notifications, the lock screen picture, idle lock, the Chromebook
   keyboard keys (keyd) and window keys, brightness/volume keys and their
   pop-up, the Print key, Task Manager (every tab, run as administrator),
   screen scale, 60 Hz in Battery saver, finger and face sign-in, graphics
   and firmware pages, the installer's steps, live session, keyring at
   first login. Every "worse" or "missing" is a finding (blocker unless the
   owner already accepted it); every "better" is listed for him.
3. **UI/UX reviewers, by area, each against "The owner's UI checklist"
   (all 19 rules) and the audit section's dimensions** (consistency, fit at
   1366 x 768, flow and clicks, keyboard and focus, states: empty, loading,
   error, offline, no battery, long names, many items; contrast and target
   sizes, text scale 1.25; motion):
   - A: taskbar, tray, quick settings and its pages, clock/notifications,
     Start, desktop and its menus;
   - B: Task view, Alt+Tab, hover previews, window animations, title bars of
     our apps and of apps without their own, window placement;
   - C: Settings, every page;
   - D: Files, Terminal, Text Editor, Image Viewer, Calculator, Screenshot,
     Task Manager, App Centre, Drivers;
   - E: lock screen, login screen, installer launch, first-login set-up;
   - F: one cross-cutting reviewer for "one design": puts the same kind of
     element from every area side by side (header bars, buttons, fields,
     cards, menus, dialogs, icons, type sizes) and reports every mismatch.
   Each also lists where KiteOS is already better than Windows 11 and where it
   could be (owner: Windows 11 is the floor).
3b. **Overflow stress test** (owner: "on final audit, please do stress test
   to element that possibly have overflow"). One reviewer feeds every
   element that shows variable content the worst case and screenshots it at
   1366 x 768 and at text scale 1.25: very long names and titles (60+
   characters, no spaces, mixed scripts such as Indonesian, German compound
   words, Chinese, Arabic right-to-left, emoji), many items (40 windows on the
   taskbar and in Alt+Tab and Task view, 12 tray icons, 30 notifications,
   200 Start apps and full folders, 15 Wi-Fi networks with long SSIDs, 20
   Bluetooth devices, 10 sound outputs, 9 tabs in Files and 30 in a stress
   run, 5,000-file folders, 100 desktop icons, 10 desktops), long values
   (battery "100 % · 10 h 59 min left", huge file sizes and dates, a 40-digit
   number in the calculator, a 300-character notification body with a long
   URL, a long keyboard-layout name), small and large windows (minimum sizes
   and maximised), and empty values. Expected everywhere: text ellipsised
   with a tooltip, or wrapped where wrapping is right; scrolling instead of
   growing past the screen; nothing clipped, overlapped or pushed off its
   card; buttons never squeezed below their size; a centred group stays
   centred until it truly cannot. **Named by the owner, so each gets its own
   screenshots**: Alt+Tab (1, 12, 40 windows, very long titles, tiny and
   huge windows, minimised ones), **tooltips** (every tooltip in the shell
   and apps with very long text: wrapped to a sensible width, never off the
   screen edge, never covering its own anchor at the screen bottom), **Task
   view** (40 windows, long titles on the pill labels, the search field with
   a long query and no match, the desktop strip with 10 desktops and long
   names), and the taskbar hover previews (8 windows of one app, long
   titles). Every failure is a finding with a screenshot. Stand-ins may be extended for this (more networks, devices,
   outputs in `rig-laptop`).
4. **Fluid check** (reviewer B or a separate one): frame bursts of every
   animation; anything blocking the main loop (an open, a search, a Settings
   page) timed; idle CPU and wake-ups of the shell with nothing on screen
   (`top`, `/proc/PID/status` voluntary switches over a minute) to prove
   "battery first". Says plainly that real smoothness needs real hardware.
5. **Findings** go into `docs/AUDIT-desktop2.md`: id, area, checklist rule,
   severity (blocker / should / nice), what, where (file), screenshot,
   proposed fix. Ranked.
6. **Fix round(s)** by Opus agents grouped by file ownership; then the
   reviewers re-look at their screens; repeat until blockers and shoulds
   are done. What is left goes to the owner as a short list with screenshots.
7. Hand-off: DESKTOP2.md's State section, commit, push, and what only real
   hardware or a GitHub ISO build can prove.
