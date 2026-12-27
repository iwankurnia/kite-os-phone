# Handoff: KiteOS

This is the state of the project when it moved from the Claude Code cloud
session that built it to the owner's local machine. Read this before changing
anything.

## What was asked

The owner (a senior IT engineer) asked for:

1. A lightweight Debian-based distro for an **HP Chromebook 11 G8 EE** (very
   limited RAM, CPU and storage).
2. A nice **ChromeOS-like UI**, with boot and login that work well.
3. **Hibernation** (a must).
4. **Brave** as the browser and **ONLYOFFICE** as the office suite.
5. When installing an app, an **option to put it on an external disk**, both
   the program files and the config/data. Install internally first, copy to the
   external disk, then symlink back.

Follow-up requests, all done:

- A ready-to-use ISO with the installer.
- A report of RAM, storage and CPU use while running Brave.
- Remove unneeded apps and scripts.
- Test the external-drive feature.
- Test everything: UI, every app, login, booting.
- Make the tray icons look nice: **KiteOS's own icons at one uniform size**.
- Send the ISO and put the work on GitHub (`iwankurnia/kite-os`).

## Current state

| | |
|---|---|
| Last commit | see `git log` |
| Releases | v1.0 cloud-built (VM-tested); v1.1 Brave VA-API; v1.2 has a vivid white-screen bug (use 1.2.1+); v1.2.2 skipped; **v1.2.3 boots and works on the HP Chromebook 11 G8 EE** from USB (animations, Bluetooth audio, drive icons, vivid colours); v1.2.4 adds picom fades, stronger shadows and touchpad tap-to-click/natural scrolling (not yet on the device); **v1.3.0** (Latest) replaces the shelf and rofi with the windows and mac layouts, and its `xfwm4.xml` (xfwm4's own compositor, no picom) replaces 1.2.4's fades and shadows; **v1.3.1** (2026-11-24) fixes everything the 1.3.0 VM test and code review found (installer Desktop choice, live switch without restarting xfwm4, `/boot` move guard, light login screen, Chromebook/standard window keys); **v1.3.2** (2026-11-24, newest) fixes what the 1.3.1 VM test found (US keyboard kept, live switch really changes the window theme, `kite-layout keys` applies at once, panel plugins back inside the panel for RAM, App Centre chooser and blank USB sticks, plain menu names, windows moved out from under the mac menu bar). v1.3.2 was released without a re-test; it was installed on the device on 2026-11-24. **v1.4.0** (2026-11-24, Latest, newest) is the `laptop-fixes` branch below (windows layout only, Papirus icons, lightdm-gtk-greeter login and lock screen, Task Manager, VS Code and git, keyring); VM test 34/34 passed, not yet on the device. Every release from 1.2.3 carries the kite-*.deb files for `kite-update`. From v2.0.0 (branch `v2.x`, a full release not marked latest) 1.x and 2.x are separate lines. `kite-update` reads the installed major from the desktop package (kite-shell 2.* or kite-desktop 1.*, the higher wins) and picks from GitHub's release list (drafts, pre-releases and malformed tags skipped, tags compared as numbers): 2.x (kite-system 1.5.0, `FOLLOW_MAJOR = None`) takes the newest release of 2 or any later major, never v1.*; 1.x (kite-system 1.3.4 in v1.6.1, branch `v1-kite-update-major`, `FOLLOW_MAJOR = 1`) stays on v1.*. 1.x to 2.0 is only a new installation from the 2.0 ISO. 1.x computers on 1.6.0 or older still follow GitHub's "latest" until they have 1.6.1; from v2.0.2 (owner, 2026-12-03) "latest" is the newest 2.x release, so such a computer would be offered 2.x packages (update it to 1.6.1 first) |
| Base | Debian 13.8, kernel 6.12.117, XFCE 4.20, Calamares 3.3.14, Brave 1.100.58, ONLYOFFICE 10.0.0 |
| Tests | `sudo tests/run-all.sh`: 38 scripts lint-clean, 35 system and 31 storage checks pass |
| Verified in a VM | 1.2 shelf build: everything in [TEST-REPORT.md](TEST-REPORT.md). 1.3.0 and 1.3.1: full VM runs by a cloud Claude session (live, every installer page, Mac-style install, installed boot, layout switches, keys, App Centre, kite-storage safety) and by the GitHub "VM test" workflow (below). 1.3.2: not VM-tested. 1.4.0: GitHub VM test passed, 34 of 34 checks (run 45430760357, 2026-11-24); screenshots of the live desktop, installer Summary, login screen and installed desktop looked right |
| **Not verified** | Anything needing the real Chromebook: keyboard map (Search key, top row), SOF audio, Wi-Fi, brightness keys, lid suspend, real hibernate timing, and the ONLYOFFICE editor (crashes under QEMU emulation only; works natively) |

## Changes carried over from the installed laptop (2026-11-24)

KiteOS v1.3.2 was installed on the HP Chromebook 11 G8 EE that morning. The fixes
made on the device were brought into the repository (kite-desktop 1.3.0,
kite-system 1.2.2, branch `laptop-fixes`), released as **v1.4.0** the same day:

- **The mac layout is gone** (owner's call, 2026-11-24: focus on the windows
  layout). Removed: `layouts/mac`, the `KiteOS-Tray-Mac` icons, the
  installer's Desktop page (packagechooser + contextualprocess), `kite-layout
  --system` and `/etc/kite/layout`, the move-windows-below-the-menu-bar code
  (and the `wmctrl` dependency), Qogir and WhiteSur in the themes hook, the
  installer layout pictures (`artwork/layout-*.svg`). `kite-layout` stays: it
  sets up new accounts, `kite-layout keys`, and `kite-layout windows` puts the
  desktop back. An account still on mac gets windows at its next login (its
  state file says `mac`, which no longer counts as set up). The VM test has no
  `layout` input any more.
- Panel plugins in their own processes again (`force-all-internal` false):
  fixes the panel crash above. Costs RAM (six wrappers, ~200 MB).
- `libxcb-shape0` in kite-desktop's Depends and the ISO list, so ONLYOFFICE starts.
- Hibernation swap: RAM + min(RAM/2, 4 GiB). Existing installs keep their
  swap file until `sudo kite-hibernate-setup` is run again (it grows it; swap
  in use must fit in RAM, or add a temporary swap file first).
- Papirus-Light icons, tray included. The `KiteOS-Tray-Windows` and `KiteOS`
  icon themes (and `artwork/status-icons.py`) are gone too; kite-desktop's
  postinst clears the icon caches the ISO build left in their folders. The
  `KiteOS` pack's drive-icon links are not needed: Papirus resolves those names
  through GTK's fallbacks (`drive-harddisk-solidstate-sdio` →
  `drive-harddisk-solidstate`). Start and Search use
  `kite-start-symbolic` and `kite-search-symbolic` from hicolor (the tray
  pack's glyphs, which fill the button; Papirus' own look small).
- Bluetooth tray applet starts at login again (the skel file hiding it is gone;
  ~106 MB of RAM measured on the device).
- Taskbar 36 px (was 48), tray in one row with `square-icons` off and narrow
  tray buttons in `gtk.css`.
- Borders instead of pop-up shadows: 1 px line along the top of the taskbar
  and around menus and pop-overs, `show_popup_shadow` false. No border on the
  Whisker menu (owner's call). xfce4-panel has no per-panel CSS name, so a
  rule on `.xfce4-panel.background` hits every panel.
- Clock calendar pop-up restyled in `gtk.css`: roomy rows,
  quiet day names and arrows, no week numbers (`show-week-numbers` false in
  `xfce4-panel.xml`), today as a blue number with a short bar under it.
  GtkCalendar (GTK 3.24 `gtkcalendar.c`) draws its parts on child CSS nodes,
  so the rules are `window.background > calendar > calendar.header` etc.
  (`window > calendar.header` never matches); cell padding goes on the
  `.day-number` / `.day-name` classes. It draws each number at the TOP of its
  cell, so the room is added below the numbers, and a filled "today" tile
  would show the number off-centre: hence the bar (a `linear-gradient`
  background image). Font size and weight of the parts are ignored, and the
  window cannot have round corners (no alpha channel). Its shadow stays: it
  follows `show_frame_shadow`.
- `border-spacing` is not a GTK 3 CSS property (the tray rule had it; removed).
- **Login and lock screen, one look.** slick-greeter is replaced by
  `lightdm-gtk-greeter` (0.6 MB vs 1.8 MB): xfce4-screensaver's lock dialog is
  built from the same widget names (`login_box`, `content_frame`,
  `prompt_entry`, `login_button`, `buttonbox_frame`, `panel_window`, under a
  `.lightdm-gtk-greeter` node), so `/usr/share/kite/login/kite-login.css`
  styles both: the greeter through the `KiteOS-Login` GTK theme (Fluent-Light
  + that file), the lock dialog through an `@import` at the end of the
  desktop's `gtk.css` (a trailing `@import` works in GTK 3). Frosted card
  with a border (a `box-shadow` gets clipped at the card's holder and leaves
  square corners). Greeter config: `/usr/share/lightdm/lightdm-gtk-greeter.conf.d/50-kite.conf`
  (sorts after Debian's `01_debian.conf`; read order is `/usr/share`, then
  `/etc/xdg`, then `/etc/lightdm/...conf.d`, last wins). `lightdm --test-mode`
  previews it in Xephyr, but LightDM clears the greeter's environment: a
  `greeter-wrapper` script can set `XDG_DATA_DIRS`/`XDG_CONFIG_DIRS`.
- Lock screen picture: the lock dialog draws the desktop wallpaper of its
  monitor (`/backdrop/screen0/monitor<name>/workspace0/last-image`), which CSS
  cannot replace (GtkOverlay draws no CSS background). So the locked screen
  shows the wallpaper too: screensaver theme `screensavers-kite-wallpaper`
  (`/usr/lib/kite/desktop/kite-lock-picture`, the stock slideshow on a folder
  holding only the wallpaper; ~0.6 % CPU, ~80 MB while locked), mode 2 in
  the skel `xfce4-screensaver.xml`. The dialog is a GtkPlug: to preview it,
  embed it in a GtkSocket (it prints `WINDOW ID=`).
- Settings > Login Screen (`kite-login-settings`, Python GTK): your picture
  (eight KiteOS avatars in `/usr/share/kite/avatars`, or your own; cropped to
  256 px, `~/.face` + AccountsService `SetIconFile`, no password: the greeter
  cannot read a 700 home) and the login background (`pkexec
  kite-login-theme`, polkit action `org.kiteos.login-theme`). kite-login-theme
  writes `/etc/lightdm/lightdm-gtk-greeter.conf.d/90-kite-login-background.conf`;
  your own picture is copied to `/var/lib/kite/` (checked by its first bytes).
  Existing installs keep slick-greeter installed (it was in the ISO list);
  `sudo apt purge slick-greeter` after updating.
- **Calamares writes the greeter into `/etc/lightdm/lightdm.conf`**
  (`greeter-session=`, the first greeter it finds), and LightDM reads that file
  *after* `lightdm.conf.d`, so it beats `50-kite.conf`. Removing slick-greeter
  on the device left a blank login screen (the owner reinstalled it from a
  console). Fixed: `preferred_greeters` in `displaymanager.conf`, and
  kite-desktop's postinst rewrites that one line on installed systems. Check
  with `sudo lightdm --show-config | grep greeter-session` before removing a
  greeter.
- **Keyring, first login:** the login keyring that PAM *creates* (first login
  after gnome-keyring is installed) was not published on D-Bus in that
  session (`/org/freedesktop/secrets/collection/login` listed but "does not
  exist"), so VS Code said the keyring was unavailable. From the next login it
  is loaded from disk, unlocked by PAM and published. On a new install that
  first login is the first session; not worked around yet.
- Nine new wallpapers next to Bloom, Aurora and Waves: Dunes, Lagoon,
  Nightfall, Horizon, and (subjects and palettes from Unsplash's wallpaper
  section, as reference only; the art is original) Mist, Mirror, Cabin, Meadow,
  Coast. All wallpapers and login backgrounds are 1920 x 1200 now (the owner
  has a 1920 x 1200 monitor; a 1920 x 1080 picture would be enlarged 11 %
  there, while 16:9 screens just trim a band of a 16:10 one):
  `artwork/render-wallpapers.py` renders the 1920 x 1080 SVGs 1200 high and
  crops the sides around each subject (`FOCUS`). 53-143 KB each, 1.1 MB in
  all. It uses GdkPixbuf's SVG loader, so it runs without rsvg-convert.
- **Task Manager** (`kite-tasks`, Python GTK, replaces xfce4-taskmanager and
  its Ctrl+Shift+Esc): Processes grouped like Windows (walk up the parents to
  a launcher in `DESKTOP_SHELL`: panel `wrapper-2.0`, `xfce4-session`,
  `xfsettingsd`...; apps launched from the taskbar are children of the panel
  plugin wrapper), a group is an app when a process has a window
  (`_NET_CLIENT_LIST` + `_NET_WM_PID` via ctypes libX11), named and iconed
  from its .desktop file (exact desktop id wins: thunar.desktop over
  thunar-bulk-rename; launcher suffixes like `.distrib` dropped). Memory =
  `RssAnon` from `/proc/PID/status` (cheap, readable for everyone; PSS from
  `smaps_rollup` took 0.2 s a refresh on the N4020). Performance (CPU, memory
  + swap + zswap from `/proc/meminfo`, eMMC from diskstats, Wi-Fi, battery),
  Startup apps (Hidden= in ~/.config/autostart; KiteOS essentials locked).
  Disk per process: `/proc/PID/io` read_bytes + write_bytes (others' only as
  root: "—"). Network per process: TCP byte counters from `ss -tinpH state
  established` (55-130 ms, run asynchronously, only while Processes is
  shown); UDP/QUIC has no counters on Linux without packet capture (nethogs
  needs root and libpcap), so Brave's YouTube/Google traffic is missing there,
  as the column's tooltip says. Labels in Performance have fixed widths: a
  changing width resized the tile list and moved the graph card each second.
  Run as administrator: pkexec with `exec.allow_gui` (polkit
  `org.kiteos.tasks`), `PKEXEC_UID` says whose apps are "yours". The data code
  runs without GTK (`kite-tasks --dump`; tests on a fake /proc).
- **VS Code and git on the ISO** (owner's request). VS Code from
  `packages.microsoft.com/repos/code`, key `microsoft.asc`
  (BC528686B50D79E339D3721CEB3E94ADBE1229CF, pinned as EB3E94ADBE1229CF in
  `fetch-vendor-keys.sh`; fingerprint checked on learn.microsoft.com/linux/packages
  and the repo's InRelease verified with it, 2026-11-24). Microsoft's
  `microsoft-2025.asc` is for repositories made after April 2025; watch for the
  code repository moving to it. The archive is named `vscode` on purpose:
  VS Code's postinst then sees the repository listed and adds no second
  copy (it only writes `/usr/share/keyrings/microsoft.gpg`; no `set -e`, so a
  missing gpg cannot fail the build). VS Code adds roughly 100 MB to the ISO
  and 400 MB installed; it is a Start menu favourite (kite-layout). Existing
  installs: `sudo apt install code git` (the laptop has both).
- Keyring: `gnome-keyring` + `libpam-gnome-keyring` in kite-desktop's Depends
  (10 small packages, nothing always-on: the daemon is socket/D-Bus
  activated). VS Code found no Secret Service at all. Debian's LightDM PAM file
  already has `-auth`/`-session optional pam_gnome_keyring.so auto_start`
  (the `-` skips a missing module), so the login password creates the "login"
  keyring at the first login and unlocks it at every login, no prompt; the
  package's pam-config adds it to `common-password` so `passwd` keeps them in
  step. The live session logs in without a password, so there an app that
  wants the keyring will ask.

Layout files reach an account only at first login or on `kite-layout windows`, so
`kite-update` alone does not change an existing desktop.

## Changes on 2026-11-25 (Windows laptop, not released yet)

kite-desktop 1.4.0, kite-system 1.2.3, kite-storage 1.1.3:

- **Animations are back: xfwm4 + picom** (owner's call). The owner first asked
  for Compiz; a full port was built and tried in a Debian 13 container
  (gtk-window-decorator drawing Fluent-Light's Metacity theme, keys mapped
  from xfwm4's, xfwm4 fallback), then he chose xfwm4 + picom instead. None of
  the Compiz work is in the repository. Worth knowing if it comes up again:
  Compiz used ~125 MB (with its decorator) against xfwm4's 66 MB under
  software OpenGL, Fluent's Metacity theme centres titles (`x=` of each
  `<title>`, both the `version="< 3.1"` and `">= 3.1"` ones), and the
  decorator needs `librsvg2-common` for the theme's SVG buttons.
- picom 12.5 setup is the 1.2.x one brought back (`start-compositor` from
  `/etc/X11/Xsession.d/46kite-compositor` and XDG autostart; xfwm4's
  compositor off while picom runs, back on when picom is missing, exits or
  `ANIMATIONS=0` in `/etc/kite/display.conf` or `~/.config/kite/display.conf`),
  with a new `/etc/kite/picom.conf` for the windows layout. The owner asked
  that the animations "not look weird": windows fade in/out with a 96 % zoom
  in 0.15/0.12 s (also minimise/restore); panel pop-ups (`Wrapper-2.0`: Start
  menu, calendar) and notifications only fade; menus and tooltips fade in
  0.08 s with no shadow; the taskbar and desktop never move and have no
  shadow; **no `geometry` animation** (picom stretches the window's old
  picture while it resizes, maximises or tiles, which looked wrong);
  full-screen windows are unredirected. Shadows follow xfwm4.xml's rules
  (none under the taskbar or menus). Tests in `test-system.sh` hold those
  rules (every duration < 0.16 s, scale ≥ 0.96, no geometry trigger).
- `kite-layout windows` / `keys` with picom running leave xfwm4's compositor
  off (the layout's xfwm4.xml says `use_compositing` true for the fallback).
- **Saving power on battery** (after 6cf3296; owner's choices: TLP + KiteOS
  settings, strong saving with a way out, services on E-cores, all cores
  kept on). kite-system depends on Debian's **tlp 1.8.0**;
  `/etc/tlp.d/60-kite.conf` on battery: EPP `power`, turbo and HWP dynamic
  boost off, platform profile low-power, PCIe ASPM powersupersave, runtime PM
  auto, USB autosuspend (TLP itself skips usbhid input devices, audio,
  printers; KiteOS also skips btusb so Bluetooth audio does not drop),
  Wi-Fi power saving, Bluetooth off on unplug when unused, NMI watchdog off,
  60 s write-back. `/usr/sbin/kite-power` (Python, fake-/sys tests) does the
  rest on each power_supply change (`90-kite-power.rules` → oneshot
  `kite-power.service`, also at boot after tlp.service; it needs
  `After=multi-user.target` like tlp.service itself, or multi-user.target
  orders itself after it and systemd drops the boot start as an ordering
  cycle: v1.5.0 shipped with that, fixed in kite-system 1.2.4, and the VM
  test now checks `/run/kite/power` after boot): Intel hybrid CPUs
  (`/sys/devices/cpu_atom/cpus`) get `system.slice AllowedCPUs=<E-cores>`
  (runtime) while saving; i915 `gt_max/boost_freq_mhz` at RPn + 60 % of the
  range (UHD 600: 470 of 650 MHz); `/run/kite/power` = ac / saving / full.
  **Low-end CPUs keep their boost on battery** (owner, 2026-11-25: 1.1 GHz
  is not enough for the web): no P/E split and ≤ 4 logical CPUs
  (`/sys/devices/system/cpu/present`; the N4020 has 2) → kite-power writes
  `/etc/tlp.d/61-kite-boost.conf` (BOOST_ON_BAT=1, HWP_DYN_BOOST_ON_BAT=1,
  EPP balance_power) and re-runs `tlp start` once (first boot on that CPU;
  `tlp ac` if at full speed); other CPUs get it removed; postrm removes it.
  `kite-power full` (TLP's manual AC mode, `tlp ac`, + a flag in /run) and
  `auto` (`tlp start`) are behind Settings → Battery (`kite-power-settings`,
  polkit `org.kiteos.power`, allow_active yes). `start-compositor` is now a
  loop: picom on battery too by default (owner, 2026-11-25:
  `ANIMATIONS_ON_BATTERY=1` in display.conf); with `ANIMATIONS_ON_BATTERY=0`
  xfwm4's compositor while saving (checked every 5 s), picom again plugged
  in or at full speed; one
  copy per session (flock), and after each picom start it re-sets
  `_GTK_FRAME_EXTENTS` on open windows: picom 12.5 checks rules on windows
  open at its start before reading their properties, and neither its
  SIGUSR1 reset nor waiting fixes Brave's pale box; re-setting the property
  does (measured). Brave policy `BatterySaverModeAvailability: 2`.
  kite-desktop depends on x11-utils (xprop). **Only the device can confirm**
  that the N4020's intel_pstate offers EPP (HWP), the real discharge rates
  and that nothing (Wi-Fi, Bluetooth audio, the touchpad) misbehaves with
  the deeper power states; the checks are in INSTALL.md's list. Tried in
  the container: kite-power with no battery, the compositor switch both ways
  with Brave open (no pale box), Settings → Battery; pkexec is not there.
- **Desktop kept in memory** (owner, 2026-11-25: the pointer and moving
  between apps must not lag when memory is low). **KiteOS 1.x (XFCE) only:**
  none of what this paragraph describes (lightdm drop-in, `kite-ui-protect`,
  `protect-ui`) was ported to 2.x; only the MGLRU part at its end is in both.
  The 2.x design (2026-12-07, docs/notes/recovery-audit.md item F): kite-system
  drop-ins give `session-.scope` (Wayfire, the shell, the lock and login
  screens) `MemoryLow=256M`, `user@.service` and the user manager's
  `session.slice` (session D-Bus, PipeWire, WirePlumber, portals) 128M,
  `user-.slice`/`user.slice` 384M to pass it down, `keyd` and
  `systemd-logind` 16M in `system.slice` (32M); apps leave the session scope
  through `/usr/lib/kite/shell/kite-run-app` (own `app-kite-*.scope` in
  `app.slice`, oom_score_adj 200). The shell's launch sites (Start, taskbar,
  desktop icons, notifications, Close and reopen) and Wayfire's app key
  bindings still have to use it; until then apps share the session scope's
  protection. earlyoom thresholds unchanged (polling cost, see the comment in
  its drop-in). 1.x: the X server lives in
  lightdm.service (lightdm spawns it; the session has its own scope):
  drop-in `MemoryLow=256M`, `MemorySwapMax=0`, and `system.slice` gets
  `MemoryLow=256M` because protection is handed down the tree. xfwm4 and
  picom live in the session scope with every app, and the user manager may
  not move processes out of a logind scope (common ancestor
  user-<uid>.slice is root's), so `/usr/lib/kite/kite-ui-protect` (root via
  pkexec, polkit `org.kiteos.ui-protect`, allow_active yes, any/inactive no)
  moves the caller's own `/usr/bin/xfwm4` and `/usr/bin/picom` (exe checked,
  nothing from argv) into `kite-ui-<uid>.scope` (StartTransientUnit in
  user-<uid>.slice, MemoryLow 128 MiB, MemorySwapMax 0; AttachProcesses
  when it exists or the login race is lost); `user.slice.d` and
  `user-.slice.d` pass the 128 MiB down. `start-compositor` runs
  `protect-ui` (waits ≤ 30 s for xfwm4, then pkexec) at login and after each
  picom start. Not protected on purpose: xfce4-panel, xfdesktop,
  xfsettingsd, xfce4-session, as apps started from them inherit the cgroup.
  An xfwm4 respawned by xfce4-session is unprotected until the next picom
  start or login. kite-system adds MGLRU with `min_ttl_ms=1000`
  (tmpfiles, ChromeOS's thrashing guard: shared library pages charged to
  other cgroups stay in memory while used). Tested with fake /proc, busctl
  and systemctl only; **only the device can confirm** the cgroup values and
  the feel under pressure (INSTALL.md list).
- **Task Manager, compact and flatter** (after 77102ba, owner's requests):
  opens at 720 x 500 (was 980 x 640, really 980 x 691 because of the graph
  heights), 16 px icons and tight rows, smaller paddings, graphs and figures
  on every tab. No Apps / Background / System sections: one list of groups,
  every column sorts all of it. Performance: a tile and graph for every drive
  (`disks()`: /sys/block without loop, zram, ram, dm, optical, eMMC boot
  areas or empty readers; system disk first, "USB drive (sda)", "SD card
  (mmcblk1)"), re-checked every 2 s so a USB stick appears and disappears
  while the window is open (tested on a fake /sys); used/free over each
  drive's mounted partitions. kite-desktop now depends on python3-gi-cairo:
  the graphs need it (until now it came in through another package).
- **Double-clicking a .deb installs it through App Centre** (owner's request):
  `kite-install-package.desktop` (kite-storage, NoDisplay, the default for
  `application/vnd.debian.binary-package` and `application/x-deb` in
  `/etc/xdg/mimeapps.list`) runs `kite-app-centre --install-file FILE`. App
  Centre (now `HANDLES_OPEN`, so a file reaches an already-open window) reads
  the file with `dpkg-deb -f`, refuses another architecture, compares with
  the installed version (install / upgrade / reinstall / downgrade), runs a
  non-root `apt-get -s install FILE` for extra packages, removals (a kite-*
  removal is refused) and unmet dependencies, then asks with a trust warning;
  the external-disk choice as for other apps. `kite-storage install` takes
  `.deb` files (copied to a 755 temp folder for apt's sandbox user, removed
  afterwards; moves use the package name) and `--reinstall` /
  `--allow-downgrades`. Tried in the container: install, upgrade 1.0 → 1.1,
  reinstall, arm64 refused, all in one App Centre window.
- **Debian's own picom autostart is switched off**: picom's
  `/etc/xdg/autostart/picom.desktop` would start a second, plain picom at
  login (racing start-compositor; it lost in tests but could win). KiteOS
  hides it with `/usr/share/kite/xdg-config/autostart/picom.desktop`
  (Hidden=true), found first because `45kite-user-init` puts that folder
  before /etc/xdg in XDG_CONFIG_DIRS (startxfce4 keeps a pre-set value);
  Task Manager's Startup list leaves such entries out. A conffile in /etc is
  not edited or diverted.
- **VLC** on the ISO (Debian, no Recommends; VA-API through
  intel-media-va-driver) and the default for audio and video files
  (`/etc/xdg/mimeapps.list`). It is in the ISO list only, not a kite-desktop
  Depends (an app, like Brave): existing installs need `sudo apt install vlc`.
- picom is a kite-desktop Depends, so `kite-update` brings it; it starts at
  the next login with no `kite-layout` run needed.
- **picom backend xrender, not glx.** With glx, a taskbar started while
  picom ran (`kite-layout windows`/`keys`, a panel crash) stayed invisible
  until picom restarted, every time; not a config issue (a bare `backend =
  "glx"` did it), not damage tracking (`use-damage = false` did not help),
  not `xrender-sync-fence` or `glx-no-rebind-pixmap`; egl is missing
  `EGL_KHR_image_pixmap` under Mesa's software GL and is experimental. xrender
  showed the taskbar every time and draws the same animations; on the device
  X's glamor runs it on the GPU (measure CPU there).
- **Shadows matched to xfwm4's by measurement**: under xrender picom's
  shadows came out ~1/3 as strong as glx's; radius 22, opacity 0.70, a 3 px
  drop gives 48/37/23/11/3 levels darker at 3/6/10/15/20 px below a window
  against xfwm4's 50/39/26/12/2.
- **Taskbar window pop-up, Windows 11 style** (owner's design steps): a light
  grey card (`#ececec`) so the often white previews stand out, rounded 8 px
  and with a shadow by a picom rule (GTK cannot: no alpha channel), plain
  tiles grey on hover, the close button only on the hovered window, titles
  never bold or italic ("KiteOS Plain", `/etc/fonts/conf.d/45-kite-plain.conf`:
  Inter at regular weight whatever is asked; docklike writes `<b>`/`<i>`
  markup that CSS cannot undo), also for apps with one window
  (`noWindowsListIfSingle=false`). Previews a fixed 120 px high, width from
  the window's shape between 160 and 264 px, each tile as wide as its
  preview: that needed a patch to docklike (below). GTK gives the pop-up
  window no `popup` class, so `window.popup …` rules never matched; the patch
  gives it `.docklike-popup`.
- **kite-docklike**: Debian's xfce4-docklike-plugin 0.4.3-1 with
  `patches/xfce4-docklike-plugin/01-kite-preview-height.patch` (new setting
  `previewHeight`; the pop-up's style class), built from Debian's source by
  `scripts/build-patched.sh` (in `build.sh`, so in the ISO build), as the
  binary package `kite-docklike` 0.4.3-1+kite1 that Provides, Conflicts with
  and Replaces `xfce4-docklike-plugin` (owner: renamed so an update from
  Debian or upstream never replaces it). It is in the release's kite-*.deb
  files; `kite-update` offers it where Debian's plugin is installed
  (`TAKES_PLACE_OF`). kite-desktop depends on it. The source version is
  pinned: when Debian updates the plugin, the build fails until the patch is
  checked and the version and revision raised. An explicit `apt install
  xfce4-docklike-plugin` would swap Debian's back; `apt upgrade` does not.
- **Brave's "pale box" under picom (solved).** Brave draws its own frame and
  soft shadow in a transparent 16/16/10/32 px margin (`_GTK_FRAME_EXTENTS`).
  picom added its own shadow round the whole window, margin included, so
  Brave's soft margin sat inside a dark rim with a hard edge and read as a
  pale box. Brave's pixels are identical under both compositors (read with
  their alpha), and inside the margin picom's output equals xfwm4's; only
  outside the window picom was darker (193/214 against 235). The rule
  `{ match = "_GTK_FRAME_EXTENTS@"; shadow = false; }` fixes it: with picom
  started first and Brave opened later (the order at login), the pixels
  outside Brave equal the background (235/234), also after minimise and
  restore. Gotcha that hid it for a while: picom 12.5 checks its rules on
  windows already open at its start before it has read their properties
  (trace: `Property _GTK_FRAME_EXTENTS not found`, `result = 0`, then
  `result = 1` once the window changed), so testing by restarting picom with
  Brave open shows the box again until Brave is minimised and restored.
  Measure from the screen, not by eye: the box was a shadow, not the margin.
  ONLYOFFICE and VS Code draw their own frames with no margin and look right.
- Tried in a Docker container (Debian 13, Xvfb + noVNC, software OpenGL),
  frame by frame at x6 slow motion: window open/close/minimise/restore,
  dialogs (fade + 96 % zoom), maximise/tile (instant), Start menu, calendar,
  notifications, tooltips, menus (fade only), Alt+Tab (xfwm4's own blue
  outline box also under its own compositor), the taskbar pop-up, Thunar,
  Ristretto, Settings, App Centre, Task Manager, Login Screen, App Finder,
  Mousepad, Terminal (all with xfwm4 frames), Brave, ONLYOFFICE, VS Code,
  VLC (full screen covers the taskbar, no shadow). picom starts from the
  Xsession hook, xfwm4's compositor goes off, a picom crash and
  `ANIMATIONS=0` give xfwm4's back, the live layout switch keeps it off.
  `tests/run-all.sh` there: shellcheck clean, system 213/213, storage 41/41.
  picom used ~90 MB PSS under software OpenGL; on the device it should be
  far less: measure with `sudo kite-resource-report`. VLC's default video
  output needs real GL (in the container only its X11 output worked);
  ONLYOFFICE must be started through its launcher (it sets its own Qt
  library path; VLC brings the system Qt 5). Not built into an ISO or
  VM-tested yet.

## v1.5.2 (2026-11-25, from the device itself)

The session now runs on the Chromebook (installed on the eMMC, Claude Code
in `~/Project/kite-os`). Its first look at the checklist found that the
installer had **never applied our mount options**: `/` was `relatime` and the
ESP was world-readable. `fstab.conf` used the Calamares 3.2 `mountOptions`
key, which 3.3 ignores; 3.3 reads them from `mount.conf`. v1.5.2 ships a
`mount.conf` (`noatime` for ext4, `umask=0077` for the ESP; its `extraMounts`
are upstream 3.3.14's, because the file replaces Debian's whole) and a
3.3-format `fstab.conf`. The VM test checks both on the installed system.
Systems installed before 1.5.2 keep their `/etc/fstab`; this device's was
fixed by hand. No kite package changed, so `kite-update` has nothing new.

**Taskbar pop-up peek (kite-docklike 0.4.3-1+kite2, tried on the device
2026-11-25).** `patches/xfce4-docklike-plugin/02-kite-hover-peek.patch`:
hovering a preview 300 ms brings its window forward, leaving without a click
puts the previous window back (and re-minimises), a click keeps it and closes
the pop-up. Things that only showed on the device: xfwm4 raises the peeked
window over the (unmanaged) pop-up, which sent docklike a false "leave" and
closed it, so the pop-up is re-raised and leaves while the pointer is still
inside it are ignored; and docklike hides every other button's pop-up when one
opens, so a peek belongs to the pop-up it started in (that cancelled the first
hover). Patches are now numbered (`01-`, `02-`): `build-patched.sh` applies
them in name order. Built on the device itself (build toolchain installed
2026-11-25, ~400 MB; remove with his word).

**Lock screen after a resume, 2026-11-27 (kite-screensaver 4.18.4-1+kite1, tried on the device).**
After suspend/hibernate the lock screen's top bar (date, time) was missing
and a black strip sat at the bottom; manual locks were fine. xfce4-screensaver
stacks the unlock dialog and an info bar in one column; after a resume the
info bar was shown (empty), took 45 px (33 + 12 spacing, found with debug
logging of the column), and the 768 px dialog centred in 723 px sat 23 px too
high. Not the window guard, picom, ShowMessage on D-Bus or its geometry code
(all ruled out on the device). `patches/xfce4-screensaver/01-kite-lock-info-bar.patch`
keeps the info bar hidden while the dialog is up; built as kite-screensaver
by build-patched.sh, Provides/Replaces xfce4-screensaver, so kite-desktop's
Depends stays `xfce4-screensaver` (an old kite-update would otherwise fail
on the new dependency). kite-update (kite-system 1.2.7) now re-runs itself
once after updating kite-system, so a new kite-* replacement is offered in
the same run; from 1.2.6 it takes two runs. Upstream reports:
bbs.archlinux.org/viewtopic.php?id=270651, xfce4-screensaver issue 1.

**Task Manager network column, 2026-11-27 (kite-desktop 1.4.2, tried on the device).**
Every app showed "0 Mbps": background traffic is bytes to a few KB per
second (under the 1,250 B/s the Mbps display rounded to 0), and Brave's
bulk traffic is QUIC (UDP), which has no per-socket byte counters. Now the
column uses the memory column's units (`fmt_net`: "942 B/s", "1.5 KB/s"),
connections inside the laptop (loopback) are not counted, and a row "Not
per app (QUIC/UDP)" shows the network card's total minus what was credited
to apps (`net_total`, `uncounted`). Crediting UDP per app would need a root
packet tracer (eBPF/nethogs); the owner chose not to.

**Window guard, 2026-11-26 (kite-desktop 1.4.1, tried on the device).**
Brave restored a window from history maximised but laid out for its
un-maximised size (`_NET_WM_OPAQUE_REGION` 1398x774 in a 1366x732 window):
tab strip and window buttons above the screen, no way to move it. The owner
asked for a general fix for any app whose title bar is off screen.
`/usr/lib/kite/desktop/kite-window-guard` (Python, GTK + Wnck, ~40 MB; he
chose Python over a ~2 MB C helper; XDG autostart): rule 1 moves a normal
window or dialog back if less than 100 px of its title bar is inside the
work area (centred if it is entirely off screen, never resized, not while a
mouse button is held, at most 3 moves per window in 10 s); rule 2
un-maximises and maximises once a maximised window whose opaque region is
bigger than the window. Found on the device: xfwm4 puts a moved frame at the
requested spot plus `_NET_FRAME_EXTENTS` (2 px left, 34 px top) whatever the
gravity, so the guard subtracts it; `Gdk.property_get` cannot be called from
Python, so it reads properties with `xprop`.

**Swap sizing, 2026-11-26 (kite-system 1.2.6, tried on the device).** With
Brave open the device had 2.9 GiB of its 5.75 GiB swap in use: systemd
refuses to hibernate once free swap < Active(anon) / 0.98, and then logind
ignores the lid ("operation not supported") and critical-battery hibernate
fails. Now swap = RAM (room to hibernate) + max(10 GiB - RAM, 2 GiB) for apps
(owner's formula; 10 GiB here), at most 40 % of the root disk, and earlyoom's
swap floor (`/etc/kite/earlyoom.env`, written by kite-hibernate-setup) keeps
the RAM-sized part free (37 % here). A resize builds the new file beside the
old one and switches the old one off, so its pages move to the new file
instead of RAM; a swap file in use cannot be renamed, so the names alternate
`/swapfile` / `/swapfile2` (this device is on `/swapfile.new` from the first
try; the next resize goes back to `/swapfile`). Upgrades never resize:
installed systems run `sudo kite-hibernate-setup` themselves. Hibernate and
resume from the 10 GiB file confirmed.

**Taskbar, 2026-11-26 (kite-docklike 0.4.3-1+kite3, tried on the device).**
`03-kite-webapp-buttons.patch`: docklike groups a window by its first class
id, and Brave web-app windows are class `Brave-browser` (instance
`crx_<app id>`), so every web app joined Brave's button; now a window whose
instance name is exactly an installed launcher's `StartupWMClass` goes to that
launcher. `04-kite-new-window.patch`: "New window" first in the right-click
menu (as Shift+click), skipped when the launcher has its own "New Window"
action (Brave). `02-kite-hover-peek.patch` gained two fixes: a "leave" is
ignored only within 600 ms of a peek raise (a fast real leave reports the
pointer on the pop-up's edge, which had kept a pop-up open), and hovering
another button closes every other pop-up. Restarting the panel from a `!`
shell with `xfce4-panel -r` once left no panel at all; restart it with
`setsid -f xfce4-panel -r` (detached) instead.

**App Centre pin did nothing (kite-storage 1.1.4).** The .deb handler
`kite-install-package.desktop` also had `StartupWMClass=kite-apps`, and
docklike resolves a pin by window class before the launcher id, so the pin ran
`kite-app-centre --install-file` with no file. The handler has no window class
now; a test fails if two KiteOS launchers share one.

**Lid dead after hibernation (fixed in kite-chromebook 1.0.2, tested on the
device 2026-11-25).** After a resume from hibernation the lid did nothing
until a reboot. The lid sensor and `_LID` were fine (`/proc/acpi/button/lid`
followed the lid), but the EC never raised its ACPI interrupt (GPE 0x14
counter frozen), so logind never heard "lid closed". Cause: the EC's
host-event masks read back **all zero** after the resume; MrChromebox sets
them at a cold boot only (cold boot on this device: `SMI=0 SCI=0x14e601fb
WAKE=0`, i.e. lid, AC, battery, thermal/throttle, PD, MKBP, mode change; so
charger and battery events were lost after hibernation too). Re-enabling the
GPE in Linux and re-probing `cros_ec_lpcs` did not help; writing the SCI mask
back did. `kite-ec-events.service` saves the firmware's masks at boot
(`/var/lib/kite/chromebook/ec-masks`, never empty ones) and the system-sleep
hook `kite-ec-events` writes them back after any wake that left SCI at zero.
`sudo /usr/lib/kite/chromebook/kite-ec-events show` prints the masks. Commands
come from the kernel's `cros_ec_commands.h` (0x88/0x89/0x8D get, 0x8A/0x8B/0x8E
set) through `/dev/cros_ec`.

**KiteOS Start replaces the Whisker menu (kite-desktop 1.4.3, 2026-11-28,
tried on the device).** KiteOS Start is a Windows 11-shaped Start menu with an
Android app drawer inside, designed in Claude Design first. The menu
(`/usr/lib/kite/desktop/kite-start`, Python/GTK 3) starts hidden at login
(`/etc/xdg/autostart/kite-start.desktop`, `--background`) and stays in memory
(about 25 MB of its own); `/usr/bin/kite-start` is a sh script that asks it
over D-Bus (`gdbus`, the application's "toggle" action, about 10 ms) and
starts it only when none runs. Started cold it took 0.55 to 1.7 s to show,
mostly Python plus GTK (0.25 s) and icon lookups; now about 0.1 s. While hidden
it gets the next opening ready (search cleared, folder closed, at the top) and
`Gio.AppInfoMonitor` brings new or removed apps in, so it never needs a
restart. It is not in the kite-ui-protect scope: apps it starts would inherit
the protection. Search box on a
grey strip, "Recent apps" (one row), "All apps" in the user's own order (never
re-sorted), name and power menu on a grey strip at the bottom. Arranging is
Android-like: tiles reflow live while dragging, a drop on a tile's middle
makes or fills a folder, holding over a folder opens it, a folder with one app
left dissolves. Folders are their own small window (4 x 3, then scroll) so
picom can zoom them; it is an RGBA window that draws its own rounded white
card and a light shadow (picom's shadow strength is one setting for every
window, and a rule's `shadow-opacity` only lasts while an animation runs), with
the input shape cut to the card. Any click outside an open folder only closes
it (a capture-phase gesture on the drawer). GTK 3 hides an entry's placeholder
while it has focus, so the search hint is a label over the empty box; GTK 3's
overlay scroll bar stays about 3 s and that is fixed in GTK, so the scroll bars
are non-overlay ones faded by kite-start 0.6 s after scrolling. The
arrangement is `~/.config/kite/start.json`; the first run puts Whisker's
favourites first, in Whisker's order (KiteOS defaults on a fresh install),
settings panels in "Settings", system tools in "System". New accounts get a
launcher (`launcher-1/start.desktop`) on the taskbar; existing accounts are
switched once at login by `kite-user-init` (before XFCE starts: stops a
leftover xfconfd, turns the whiskermenu plugin into a launcher with the same
id, saves its favourites to `~/.config/kite/whisker-favourites` for the first
run, points `<Super>space` at kite-start, marks `~/.config/kite/start-menu`).
`xfce4-whiskermenu-plugin` left the Depends and the ISO (installed systems keep
it, unused). A click on Start or the Search key that takes focus from an open
drawer hides it, and the same click then asks for it again: a request within
0.5 s of a focus-out hide is ignored.

**Icon caches (kite-desktop 1.4.3).** Papirus, Papirus-Light, Papirus-Dark and
Adwaita had no `icon-theme.cache` on KiteOS: the ISO build sets them up before
`gtk-update-icon-cache` is installed, and trixie's package has no trigger to
build them later. Every GTK app then scanned Papirus's 43,000 files when it
started (0.42 s of KiteOS Start's opening). kite-desktop's postinst and the ISO
hook now build the cache for every theme with an `index.theme` (about 3 MB per
Papirus theme). kite-start also keeps each icon it draws as a PNG in
`~/.cache/kite-start/icons` (keyed by icon file, size and scale; redrawn when
the icon file is newer). picom: the drawer
slides up from the bottom (`slide-in`, `direction = "down"` means from below),
folders zoom from 85 %, the only exceptions to the short-animation rules
(tests skip just those two rules). Gotchas: a method named `run` on the
Gtk.Application subclass shadowed GTK's and re-launched itself in a loop (a
test forbids such names); an RGBA drawer window showed windows behind it
through its scrolled grid, so the drawer itself is opaque and picom rounds it.

**Accent colour from the wallpaper (kite-desktop 1.4.5, kite-docklike
+kite4, 2026-11-28, tried on the device).** `/usr/lib/kite/desktop/kite-accent`
picks the wallpaper's most vivid hue (36 hue bins weighted by saturation² ×
value on a 64 px copy), darkens it until white text has 4.5:1, and writes a
copy of Fluent-Light to `~/.local/share/themes/KiteOS-Accent-A` or `-B` (taking
turns: GTK and xfwm4 reload a theme only when its NAME changes) with Fluent's
blue (#1A73E8, hover #3181ea, press #1567d3, rgba(26, 115, 232, …)) replaced;
Fluent's GTK 3 check boxes and radios are CSS-coloured symbolic SVGs, so the
CSS is all that needs changing (assets and gtk-2.0 are symlinks). Fluent's
light greys (#d9d9d9 to #fafafa: window backgrounds, bars, borders) get 5 % of
the accent (TINT; the owner tried 12, 6, 8, 10, 6 on white title bars, then
asked for Fluent's own greys as the base, inside apps too, and 5 %); white
(text fields, lists, text on accent buttons) stays white. xfwm4: every title
bar, frame and button image, inactive ones too, is Fluent's grey with the
tint, greys scaled so symbols stay dark; the close button's red is kept.
After a switch the unused copy is emptied (8 s later, keeping only its asset
links, which running apps may still load) so Settings > Appearance lists one.
Task Manager and KiteOS Start use @theme_bg_color. Lock screen: the shared
card CSS (kite-login.css) uses @theme_selected_bg_color and a 5 % tint on the
card and top bar, so it follows the user's accent. Login screen: kite-login-
theme writes /var/lib/kite/login-accent.css (kite-accent --css PICTURE) for
the chosen login background; KiteOS-Login imports it, so it must exist
(a missing @import drops the whole GTK theme): postinst creates it. Wallpapers without
colour keep Fluent's blue; a theme chosen in Settings is left alone (only
Fluent-Light and the two copies are touched). `kite-accent-watch` (autostart)
runs it at login and on every `last-image` change seen by `xfconf-query -m`.
KiteOS Start and the layout's gtk.css use `@theme_selected_bg_color`;
docklike patch 05 makes "colour from theme" use the accent for the active
app's mark (upstream used the menu's text colour). Existing accounts:
`kite-user-init` turns that option on and swaps the calendar's #0067c0 once
(`~/.config/kite/accent-setup`). `kite-layout windows` re-runs kite-accent.

**Power mode slider (kite-system 1.2.8, kite-power-manager-plugins
4.20.0-1+kite1, 2026-11-28, tried on the device).** Two modes, Battery saver
and Best performance; the default follows the charger, and `kite-power
saver|full` chooses the other one (files in /run/kite holding "battery" or
"plugged": `apply`, which udev runs on every power_supply event, drops a
choice once the charger state differs, so battery-level events do not end
it); `auto` and a restart go back to the charger. Saver chosen while
plugged in uses TLP's battery settings (`tlp bat`); Brave's energy saver,
screen dimming and Bluetooth-off still follow the real charger. Controls:
a two-stop slider (Batt / Pow) in Settings > Battery and in the battery
pop-up, the latter a patch to xfce4-power-manager's panel plugin
(patches/xfce4-power-manager/01), shipped as kite-power-manager-plugins
(build-patched.sh's 5th field: the binary package it replaces when it is
not named after the source; kite-update's TAKES_PLACE_OF). Gotchas from
the pop-up: its ScaleMenuItem passes a button press to the scale in the
wrong coordinates and before "slider-grabbed", so only "slider-released"
counts (a click flips the mode); scale_menu_item_set_*_label rebuilds the
item and destroys its labels (GTK criticals, menu stopped opening); and a
plain g_spawn_async runs pkexec through an intermediate that exits, so
pkexec refused ("Refusing to render service to dead parents"): spawn with
G_SPAWN_DO_NOT_REAP_CHILD. The gauge icon is drawn at 29 px in a 32 px box
to match Papirus's brightness sun. Testing with synthetic clicks (XTest):
always release every button at the end; a held button once left the
owner's mouse dead until a restart.

**One layout, now called "desktop" (kite-desktop 1.4.7, 2026-11-28).** The
windows layout was renamed: `kite-layout desktop`, data in
/usr/share/kite/layouts/desktop, ~/.config/kite/layout says "desktop". An
account saved as "windows" is read as "desktop" (RENAMED in kite-layout), so
`--first-login` does not set it up again (that would reset the taskbar's
pins and panel); `kite-layout windows` is refused, like `mac`. Orchis (the
mac layout's GTK theme) left kite-desktop's Depends and the ISO; the
fallback when Fluent is missing is Adwaita. Installed systems keep Orchis
until `sudo apt purge orchis-gtk-theme`.

**Window switcher, Task view and gestures (kite-desktop 1.4.8,
2026-11-28, tried on the device).** /usr/lib/kite/desktop/kite-switcher
(Python/GTK, resident from autostart, D-Bus client /usr/bin/kite-switcher like
kite-start) replaces xfwm4's Alt+Tab (whose cycle keys are removed: xfwm4
draws no previews while picom composites, and its blue frame round the real
window) and Search+W. Alt+Tab: a card of window previews (kept pictures
first, live ones in idle time: 0.5 s -> 0.13 s to open), shrinks then wraps,
own soft shadow in a clear 48 px margin (a 32 px margin cut it into a band),
Alt release via a keyboard grab. Task view: full-screen RGBA window under the
taskbar (not "above": that covered the taskbar), 4 x 2 tiles then scroll
with a faded top/bottom (cairo mask), Windows 11 Task View look; it animates
its own opening (content zoom from 60 % by cairo scale in draw, backdrop and
wallpaper fade slower) and fades itself out (picom's fade did not show:
unredir; the rule sets unredir = false). kite-gestures.service (root, reads
`stdbuf -oL libinput debug-events`: the pipe held output back; the device
prints a repeat count before the time) sends swipes to the session over
D-Bus via setpriv: up/down toggles Task view, sideways drives Alt+Tab (a flick
under 0.25 s moves one window, a slow slide one per 50 units). Task view
button = launcher plugin 21 beside Start. Existing accounts: kite-user-init
setup_switcher once (~/.config/kite/switcher-setup).

**Balanced mode, the screen, idle devices and what sleep costs (kite-system
1.2.9, kite-desktop 1.4.9, kite-power-manager-plugins +kite2, 2026-12-01;
written on the Windows laptop, NOT yet tried on the device).** Owner's
request: a third power mode, and three items from a list of further savings.

- **Balanced** (`kite-power balanced`, /run/kite/power-balanced, state
  "balanced"): only ever chosen; the charger still selects Battery saver or
  Best performance. It is TLP's battery profile (`tlp bat`, so the devices
  save as in Battery saver) with the plugged-in processor settings: while
  it is chosen kite-power keeps `/etc/tlp.d/62-kite-balanced.conf`
  (EPP balance_performance, turbo and HWP boost on, platform profile
  balanced; it sorts after 61-kite-boost.conf and wins), so TLP itself
  re-applies it after a resume. The GPU is not capped and services use every
  core. The file outlives a restart (the choice in /run does not): the next
  `apply` removes it and runs TLP again. `apply` now tunes both drop-ins
  first and runs TLP at most once. Checked against the real TLP 1.8.0 in a
  container (`tlp-stat -c` names 62-kite-balanced.conf for the four
  settings). The owner chose this meaning over "half-way on everything": on
  the N4020, Battery saver already keeps the boost, so half-way would differ
  only in the GPU cap.
- **Sliders, three stops** (Batt / Bal / Pow). Settings > Battery waits
  350 ms after the last move before switching (a drag passes the middle
  stop; each switch is a blocking pkexec), and keeps two lines free under
  the title so the slider does not move when the text changes. The battery
  pop-up (patch 01 of xfce4-power-manager) can no longer just flip the mode:
  it asks the pointer where it is when the button is let go
  (`kite_power_stop_at_pointer`: the nearest of the three stops along the
  scale's allocation), because the ScaleMenuItem's own value is not to be
  trusted (see the 1.5.15 notes). Tried with synthetic clicks and drags on
  an Xvfb + noVNC rig, not with a real touchpad.
- **Panel self refresh.** In Battery saver and Balanced, kite-power writes
  3 (I915_PSR_DEBUG_FORCE_PSR1) to `/sys/kernel/debug/dri/*/i915_edp_psr_debug`
  when `i915_edp_psr_status` says "Sink support: PSR = yes" and "PSR mode:
  disabled" (kernel 6.12: with `enable_psr=-1` PSR follows the firmware's
  VBT; any forced debug mode overrides it), and writes 0 back in the other
  modes. Not when `enable_psr=0` is on the kernel command line, the sink is
  "not reliable", or the switch is not at its default. A panel that does not
  come on within a second gets its switch back and is not tried again until
  a restart (/run/kite/panel-psr says "refused"). PSR1 only: PSR2 has more
  panel trouble. Each write makes i915 update the pipe (a fastset); whether
  that shows as a blink when plugging in or out, and whether the panel
  flickers, **only the device can tell**. Off switch: `PANEL_SELF_REFRESH=0`
  in /etc/kite/display.conf. FBC and the DC states are on by the kernel's
  defaults, so they are only reported (`sudo kite-power`, "Screen:"), with a
  warning when the DMC firmware is not loaded. The debugfs names and strings
  were read from the v6.12 source (intel_psr.c, intel_fbc.c, intel_dmc.c,
  intel_drrs.c); a newer kernel may rename them, which makes the feature
  silently do nothing, not misbehave.
- **Idle devices TLP does not reach.** TLP does PCI and USB. kite-power sets
  `power/control` from "on" to "auto" for I2C and SPI devices and for the
  controller behind each I2C bus unless that is a PCI or USB device (the set
  powertop tunes), in Battery saver and Balanced, and puts back the ones it
  changed (/run/kite/power-devices). Platform devices their drivers hold
  awake are listed by `kite-power` but left alone, and so are storage (mmc,
  SCSI): an external USB disk never autosuspends, on purpose, as apps may
  live there. `/etc/kite/power.conf`: `IDLE_DEVICES=0`, `IDLE_DEVICES_SKIP`.
  On the device it may well find nothing to change (the LPSS controllers
  are PCI devices, TLP's); the status line says.
- **What sleep costs.** `/usr/lib/systemd/system-sleep/kite-sleep-record`
  runs `kite-power sleep pre|post VERB`: time, battery energy (energy_now, or
  charge_now x voltage_min_design), the mem_sleep type and, where counted,
  the deepest-idle residency (`low_power_idle_system_residency_us` or
  pmc_core's `slp_s0_residency_usec`). `/var/lib/kite/sleep-log` keeps 30
  entries (JSON lines, world-readable); `kite-power sleep` and Settings >
  Battery give % of the battery an hour and watts over the newest 10 suspends
  on battery of ten minutes or more (`SYSTEMD_SLEEP_ACTION` tells a
  suspend-then-hibernate that ended in hibernation, which is not counted).
  The 60-minute hibernate delay is unchanged (owner: record first, shorten it
  only if the device's numbers say so). No polling anywhere: the hook runs
  twice per sleep.
- Rule from the owner the same day, now in CLAUDE.md: **battery first** for
  every new feature.

## Many computers (2026-12-01, kite-system 1.3.0; written on the Windows laptop, no ISO built yet)

Owner's direction: KiteOS should run on many laptops and desktop computers,
Intel and AMD, with good battery management on all of them, and keep working
on the Chromebook. Step 1 is hardware support (this section); step 2, not
started, is battery tuning per driver (to-do 10). His second machine is the
Windows laptop itself, a **Lenovo Yoga Slim 7 14IMH9** (83CV: Core Ultra 7
155H, Arc graphics, Wi-Fi AX211, SOF audio with a Realtek ALC287, Goodix
touch screen, ELAN touchpad, WD SN740 NVMe, Secure Boot on).

- **Firmware for everything on the ISO, only what is used on the disk**
  (his choice over "same set everywhere"). `kite-firmware.list.chroot` (21
  packages: both makers' processor updates, Intel/AMD/NVIDIA graphics, Intel,
  Realtek, Qualcomm/Atheros, MediaTek, Broadcom, Marvell, TI Wi-Fi, SOF,
  Cirrus) is installed in the live system. `scripts/fetch-firmware.sh` (run
  by build.sh) downloads the same packages to `kite/firmware/` on the ISO
  (156 MB, live-build's includes.binary) and builds `index.gz`, "package TAB
  firmware file" (4,588 lines), which is on the stick and in the installed
  system (`/usr/share/kite/firmware/index.gz`). Neither is in git.
- **`kite-drivers`** (kite-system; Settings > Drivers is `--window`): what a
  computer asks for = the firmware names its loaded drivers declare
  (`modinfo -F firmware`) plus what the kernel logged ("firmware:
  direct-loading firmware X" and "failed to load X", a Debian kernel
  message), looked up in the index. `trim` (Calamares step
  `shellprocess@kite-drivers`, in the target, after `packages` and before the
  initramfs) purges the six big sets nothing asks for (iwlwifi, atheros,
  amd-graphics, nvidia-graphics, mediatek, intel-graphics) and the other
  maker's processor updates. The small sets always stay (a common USB adapter
  works without the stick), and so does firmware-sof-signed (kite-chromebook
  depends on it). It removes nothing when it cannot read the hardware or the
  index. `install` brings back what is missing: from a plugged-in KiteOS
  stick (found mounted, or mounted read-only by label "KiteOS"), offline, else
  from Debian online. Checked against the real 6.12.118 kernel's modules and
  the real index for six kinds of computer: the Chromebook and the Lenovo
  both keep iwlwifi + intel-graphics and lose the other four (about 293 MB).
  The Chromebook's existing install is not touched by any of this (firmware
  is in the ISO's list, on purpose not in a kite package's Depends).
- **Secure Boot: the stick and the installed system start either way** (his
  choice). `lb config --uefi-secure-boot enable`; shim-signed and
  grub-efi-amd64-signed are installed, so Debian's grub-install uses the shim
  layout on every install, the Chromebook's included. Debian's signed GRUB
  has the prefix `/EFI/debian` built in (seen in the binary), while Calamares
  installs into `EFI/KiteOS` (branding's bootloaderEntryName): finish-install
  copies GRUB's pointer `grub.cfg` to `EFI/debian/` (or writes one), and puts
  the shim, GRUB and the key manager at the fallback path `EFI/BOOT`. **None
  of the boot chain has been run**: the next ISO build and its VM test are the
  first proof (the VM test checks the shim and the pointer; it does not yet
  boot with Secure Boot switched on in OVMF).
- **Hibernation under Secure Boot.** Debian's kernel refuses to hibernate
  under lockdown, and logind then ignores a lid set to
  suspend-then-hibernate. `kite-power apply` (at every start) writes
  `/run/systemd/logind.conf.d/90-kite-no-hibernate.conf` (lid = sleep) when
  hibernation is configured and the kernel is locked down (the lockdown file,
  or the SecureBoot EFI variable), tells logind, and removes it when Secure
  Boot is off again. `kite-power sleep` and Settings > Battery say why.
- **`kite-hardware`** (kite-system): a oneshot before udev loads drivers
  writes `/run/modprobe.d/kite-hardware.conf` from
  `/usr/share/kite/hardware/quirks` (tab-separated: DMI pattern, module
  candidates, options). One entry: the Lenovo's woofers
  (`hda_model=alc287-yoga9-bass-spk-pin`; the option is on
  snd-sof-intel-hda-generic in Debian's 6.12 kernel, checked; the fix itself
  is from the owner's Linux Mint kit for the same laptop). It runs in the
  live session too, so the stick itself should have full sound.
- **Peripherals** (`kite-peripherals.list.chroot`, his picks): driverless
  printing and scanning (CUPS started by its socket, avahi by its socket, no
  cups-browsed), bolt with a udev rule that authorises Thunderbolt devices
  only under IOMMU DMA protection, fwupd with its daily check masked, fprintd.
  Hook 0700 does the service switching; only an ISO build can prove it.
- Also: amd64-microcode, mesa-va-drivers and i965-va-driver for video
  decoding beyond recent Intel; installer slides and docs no longer say
  "Chromebook" where they mean any computer.
- **Asked for, not done: face login** with the Lenovo's infrared camera
  ("like Windows Hello"). Debian has no package for it; the known project is
  Howdy (GitHub, PAM module, dlib models). It is its own piece of work and a
  security decision (weaker than Windows Hello; third-party code in the login
  path), so it waits for the owner's word.
- **Not covered** (when this was written; see the later sections for
  computers without UEFI and NVIDIA's own driver): Broadcom chips that need
  the closed `wl` driver.
- **Later the same day (kite-desktop 1.4.11, container and noVNC rig only):**
  - **VM test with Secure Boot on.** `kitevm.py start --secure-boot` uses
    OVMF's enforcing build with Microsoft's keys enrolled
    (`OVMF_CODE_4M.secboot.fd`, `OVMF_VARS_4M.ms.fd`, q35 with SMM). The test
    boots the stick to its menu that way, and after the install boots the
    disk on fresh variables (no boot entry, so the fallback path with the
    shim), then checks `mokutil --sb-state`, the lid drop-in and
    `kite-power sleep`'s words. Not run yet when written.
  - **Screen scale** (`kite-scale`, kite-desktop): the scale comes from the
    screen's EDID in /sys (best mode and physical size; the built-in screen
    decides), steps 1, 1.25, 1.5, 1.75, 2, against 125 dots per inch for a
    laptop and 100 for a monitor. Up to 1.75 it is font resolution
    (`/Xft/DPI`) with the panel, its icons, the tray and the pointer sized to
    match; 2 is `WindowScalingFactor`. Set once per account by kite-user-init
    before XFCE starts (file `~/.config/kite/scale`); at scale 1 the files
    are not opened at all, so the Chromebook is untouched. `kite-layout`
    puts the scale back after rewriting the files. The login screen:
    `kite-scale-greeter.service` writes
    `/etc/lightdm/lightdm-gtk-greeter.conf.d/85-kite-scale.conf` (xft-dpi) at
    every start, or removes it. The Lenovo gets 1.25, which is also what the
    owner uses on it in Windows. Title bars keep their height (Fluent's
    window theme has one size), and KiteOS Start's icons do not grow: look
    at both on the real screen.
  - **Settings > Fingerprint** (`kite-fingerprint-settings`) drives
    fprintd's own tools and reads their output; **the fprintd PAM profile is
    off by default in Debian**, so its switch runs
    `/usr/lib/kite/kite-signin fingerprint on|off` through pkexec
    (`pam-auth-update --enable|--disable fprintd`, polkit
    `org.kiteos.signin`, always a password). Neither of the owner's laptops
    has a reader: only the "no reader" state has been seen.
  - **Settings > Firmware Updates** (`kite-firmware-settings`) shows
    fwupdmgr's own words (get-devices at opening, refresh + get-updates and
    update on the buttons). fwupd's daemon does not start in a container
    without systemd, so only the "service did not answer" state has been seen.

## The sign-in card, and three more battery items (2026-12-01, kite-system 1.3.2, kite-desktop 1.4.12)

- **The sign-in card** (`/usr/lib/kite/desktop/kite-auth-overlay`; he asked
  for a notice "like the one in macOS", then to see the animation). A GTK
  pop-up at the top centre, drawn with cairo: a ring turns round a face or a
  fingerprint, then a green tick ("It's you") or a red cross and a shake
  ("Not recognised, type your password"), then it fades. It takes no input
  (empty input shape), is started by the session's D-Bus on request
  (`org.kiteos.AuthOverlay`, service file in `/usr/share/dbus-1/services`),
  takes its orders as the actions `show (ssi)`, `ok` and `fail`, and leaves 4 s
  after the card has gone. The card's window must NOT be one of the
  Gtk.Application's windows (a hidden one keeps the program alive for
  ever: seen on the rig); `demo` holds the application itself.
  **Battery:** it draws at 60 pictures a second only while the card is on
  screen (a few seconds per sign-in) and nothing runs between sign-ins.
- **`kite-signin`** now writes four lines per method for administrator
  tasks (sudo, sudo-i, polkit-1): notice "a try starts", the method as
  `[success=ok default=1]`, `[success=done default=ignore] pam_exec ...
  face-ok`, and `optional pam_exec ... face-failed`. A match ends the
  sign-in on the "ok" line; anything else skips it and goes on to the
  password; if the "ok" script is missing the password is asked for (more,
  never less). Lock and login keep the one `sufficient` line.
  `methods_in()` now recognises a method by its module, not by "sufficient".
- **`kite-auth-notice`** sends the three events to the card and falls back
  to the plain notification when the card cannot be reached. **Found by the
  live test, not by the unit tests:** under sudo, pam_exec's shell runs as
  the person, not as root (dash gives up a set-user-ID program's root), so
  the old `setpriv --init-groups` failed and the notification committed in
  0fc74d5 never appeared for sudo. The script now sends directly when it
  already is that person and uses setpriv only as root. Events are put in
  order with `flock` (a try that fails at once must not say "failed" before
  "come down"). It needs `gdbus`: kite-desktop now depends on
  `libglib2.0-bin` (xfce4-session only recommends it).
- **Proved on the rig with a real sudo** (`scratchpad rig-signin-live.sh`:
  a compiled stand-in `pam_howdy.so` that looks for 2 s, then says yes or
  no, and the tester's own session bus): face yes = sudo runs with no
  password in 2 s and the card ticks; face no = the card shakes, a wrong
  password is refused and the right one accepted; `kite-signin face all off`
  left sudo, sudo-i and common-auth byte for byte as before. Later the same
  day the **polkit password prompt** too: a real `pkexec` (polkit 126,
  setuid `polkit-agent-helper-1`) through the polkit-1 file kite-signin
  writes: face yes = authorised without a password and the card ticks; face
  no = the card shakes and the password works. Under polkit 126 the notice
  also runs as the person (lock file in /run/user/1000); the root path
  (setpriv to the person's bus) was proved by running it as root with
  polkit's variables. Not proved: real Howdy, a real reader.
- **Fast screens at 60 Hz in Battery saver** (`kite-refresh`, kite-desktop;
  `kite-power` runs it as the person at the screen through setpriv, and the
  session runs `kite-refresh auto` once at login). Built-in screens above
  65 Hz only, Battery saver only (Balanced keeps the rate), the old rate is
  kept in `~/.cache/kite/refresh-rate`. `REFRESH_RATE_SAVER=0` in
  `/etc/kite/display.conf`. The Chromebook's screen is 60 Hz: nothing
  happens there. Only tested with a stand-in xrandr; the Lenovo's 120 Hz
  OLED will tell whether the switch blinks.
- **Keyboard backlight** off at the change to Battery saver or Balanced,
  back afterwards if still as KiteOS left it (`tune_keyboard`,
  `/sys/class/leds/*kbd_backlight*`, `KEYBOARD_BACKLIGHT=0` in
  `/etc/kite/power.conf`).
- **thermald** is on the ISO and starts only where the firmware has Intel's
  tables (`ConditionPathExistsGlob=/sys/bus/platform/devices/*/data_vault`
  in a drop-in). Cost where it runs: it reads temperatures every few
  seconds. Not on the Chromebook, not on AMD.

## Computers without UEFI: legacy BIOS boot (2026-12-01, written by a sub-agent, merged uncommitted)

The detail, the boot matrix and what is unproved are in
[notes/bios-boot.md](notes/bios-boot.md). In short:

- The ISO is a hybrid: `--bootloaders "grub-pc,grub-efi"`. **The stick's
  layout changes for UEFI computers too** (a protective MBR and a GPT with an
  EFI partition, where the old ISO had no partition table). Proved on a
  stand-in ISO built with live-build's own boot stages and Debian's signed
  loaders: it starts as a CD and as a USB stick under Secure Boot, under UEFI
  without it, and under SeaBIOS (7 cases, QEMU in software).
- The installer: `partition.conf` no longer forces GPT, so Calamares makes
  GPT on UEFI and MBR on a BIOS computer; step `shellprocess@kite-bios`
  (`installer/bios-grub`, before Debian's `bootloader-config`) swaps
  grub-efi-amd64 for grub-pc from a copy the image carries (hook 0750,
  about 130 kB, no internet needed) and records the disk for GRUB updates;
  on UEFI it ends at once. `finish-install` removes the copy.
- The VM test gained the ISO as a USB stick (UEFI and Secure Boot menus) and
  a whole BIOS part at the end (stick menu, GRUB starts Linux, a second
  install, the installed system); `KITE_VM_BIOS=0` leaves it out. A failure
  there is a failed check, not an aborted run. Expect the run to take about
  ten minutes longer.
- `tests/test-bios.sh` (44 checks) is in `tests/run-all.sh`.
- **Not proved:** no full ISO has been built with this, so the installer's
  BIOS part (hook 0750, `bios-grub` against the real debconf, the unattended
  GRUB update) has never run; the next GitHub build's VM test is that proof.
  Nothing tried on real hardware. Battery: no cost (nothing runs after the
  install).

## Two graphics chips and NVIDIA's own driver (2026-12-01, written by a sub-agent, merged uncommitted)

The detail is in [notes/graphics.md](notes/graphics.md). In short:

- **`kite-gpu`** (kite-desktop, no root): reads the chips from `/sys`; the
  default chip is the one the firmware started the screen on (`boot_vga`), a
  different chip that is not part of the processor is the dedicated one.
  `kite-gpu run CMD` adds `DRI_PRIME=<PCI path>` for Mesa's drivers or
  NVIDIA's three offload variables; `apps add ID` writes a marked copy of
  the app's menu entry into the person's own applications folder with the
  command wrapped in `kite-gpu run` (neither KiteOS Start nor the taskbar
  knows about chips). In Battery saver the listed apps stay on the
  integrated chip. Nothing runs in the background.
- **`kite-nvidia`** (root through pkexec, polkit `org.kiteos.graphics`):
  NVIDIA's own driver on request, from Debian's non-free section, chosen by
  Debian's `nvidia-detect`, built by DKMS; Secure Boot enrolment through
  `mokutil --import`; `remove` purges exactly what `install` brought.
  Proved in a fresh Debian 13 container: 142 packages before, install
  (143 brought, 476 s), remove (96 s), 142 after, the lists identical; only
  DKMS's key pair stays, on purpose. Found on the way: apt's autoremove
  keeps recommended packages (`patch`, through git), so the simulation runs
  with `APT::AutoRemove::RecommendsImportant=false`.
- **`kite-power`: `tune_gpu_sleep()`** writes `/etc/tlp.d/63-kite-gpu.conf`
  with `RUNTIME_PM_ENABLE` naming every function of the dedicated chip's
  slot, and removes it where there is no second chip (the Chromebook, the
  Lenovo: no file, one more read-out line "Second GPU"). Why: checked
  against TLP 1.8.0's own `set_runtime_pm()` on a made-up `/sys`: with
  KiteOS's plugged-in settings TLP holds nvidia and amdgpu chips, and the
  sound function of every dedicated chip, awake, and one function held
  awake keeps the whole chip on. **Battery:** nothing changes in Battery
  saver or Balanced (TLP sets everything to "auto" there already); plugged
  in and in Best performance the chip can switch off instead of idling,
  commonly a few watts. Reasoned from TLP's code and the kernel's rules,
  **not measured**: no two-chip computer was at hand.
- **Settings > Graphics** (`kite-graphics-settings`): two pages, "Chips and
  apps" and "NVIDIA's driver". Seen on the noVNC rig with a made-up
  two-chip laptop.
- `tests/test-graphics.sh` (161 checks) is in `tests/run-all.sh`.
- **The taskbar uses the person's copy too** (checked in docklike 0.4.3's
  source, 2026-12-01): pins are stored as desktop IDs (`Dock.cpp`
  `savePinned()`), looked up through the XDG folders with the person's own
  first (`AppInfos.cpp` `findXDGDirectories()`, first match kept in
  `loadDesktopEntry()`), launched from that file's path, and re-read on
  GLib's "changed" signal, so `kite-gpu apps add` takes effect at once.
- **Not proved:** anything on real NVIDIA or two-chip hardware, the watts,
  the Secure Boot enrolment screen.

## Face sign-in on the ISO: kite-howdy (2026-12-01, written by a sub-agent, merged uncommitted)

The detail is in [notes/howdy-on-the-iso.md](notes/howdy-on-the-iso.md).
In short:

- **`scripts/build-howdy.sh`** (run by `build.sh`, 8 min 50 s in a fresh
  trixie container) builds the package **kite-howdy** 3.0.2+kite1: Howdy
  from its maker's .deb (the version, URL and SHA-256 are read from
  `kite-face`, the only place they are written), dlib 19.24.9 compiled for
  Python 3.13 (no AVX, no BLAS: measured, see the note), the three models
  (all CC0), a PAM profile with "Default: no". 29 MB. It is on the ISO
  through `kite-peripherals.list.chroot`.
- **The installer** (`shellprocess@kite-signin`) now runs `kite-face trim`,
  then `kite-face install`: on a computer without an infrared camera the
  package and the 109 packages only it needed are purged (33 s, nothing
  left, `/etc/pam.d` untouched); with one, Howdy is pointed at the camera.
  Both offline. Where it cannot read the hardware, or cannot tell what kind
  of camera there is, it stays. Nothing is ticked, as before.
- **Proved offline** (a container with no network, on a base of the ISO's
  970 Debian packages): the build's self-test, dlib and cv2 import, `howdy
  version`, every `/etc/pam.d` file byte-identical after the install,
  `kite-signin face ... on/off` restoring them, and the trim. Found on the
  way: apt's autoremove keeps what something Recommends or Suggests
  (iso-codes, 23 MB), so `only_for()` switches both off.
- **The size: its own small OpenCV** (the owner chose "Build it smaller").
  The first build depended on python3-opencv, which pulls in every OpenCV
  module (VTK, LLVM, gdal): the ISO grew by about 161 MB and a laptop with
  the camera kept 656 MB. kite-howdy now carries its own cv2 4.10.0 built
  from Debian's source (core, imgproc, imgcodecs, videoio with V4L2 only)
  in `/usr/lib/security/howdy`, where only Howdy's programs find it, and
  depends on python3-numpy: a 32 MB package and 7 small dependencies
  (8.3 MB), so the ISO grows by **about 40 MB** and a laptop with the camera
  keeps about 90 MB; the trim still leaves nothing. The build's self-test
  fails if a future Howdy calls a cv2 name the small build lacks (40
  checked) or if any camera back end other than V4L2 is in it. Proved
  offline in a container; **a real V4L2 camera was not tried** (none in a
  container). `howdy test` (Howdy's camera preview) no longer works;
  nothing in KiteOS calls it, and "Add my face" reports darkness instead.
- A computer installed from an older stick, or one where it was taken off,
  still gets Howdy the old way ("Install" in the window: the maker's
  package, the internet, about 1 GB).
- `tests/test-howdy.sh` (32 checks) is in `tests/run-all.sh`.
- **Not proved:** an ISO build with it (the next GitHub build: about nine
  minutes longer), the installer step on a real install, a real infrared
  camera, adding and recognising a face.

## KiteOS Phone (2026-12-07, 2.x, opt-in package `kite-phone`)

- **2.1.28 (2026-12-10), kite-phone 1.2.11, companion 1.0.40:** over a USB cable the companion's low-latency Wi-Fi
  lock (two of them) collapsed the SH-M33's Wi-Fi uplink and Android blocklisted network after network (report
  in the owner's ~/Documents/kite-phone-wifi-lock on eyvan-farq27011). `connected_args` now sends `wifi_link`
  (`adb.is_wifi(serial)`); the companion takes ONE lock only while streaming AND over Wi-Fi (no extra: the
  phone's USB state decides). `streaming` itself is unchanged (media volume). MIN_VERSION 40.
- **2.1.27 (2026-12-10), kite-shell 2.1.22:** Task view holds a hidden taskbar up while it is open
  (`autohide.hold("taskview")`), its desktop strip and click-catching backdrop lifted by the bar's room
  (`taskview.bar_lift`). The Mac layout (Part 2 of docs/notes/taskbar-hide-and-mac-layout.md) was built and
  then dropped by the owner the same day; nothing of it is in the tree.
- **2.1.26 (2026-12-10), kite-shell 2.1.21:** the taskbar hides only for the focused maximised window (new
  `maximized` mode; `overlap` follows the focused window too), a bottom-edge swipe brings a hidden bar up, and
  Settings' four-way "Hide the taskbar"; see "Taskbar: hide only for a maximised window" below.
- **2.1.25 (2026-12-10), kite-shell 2.1.20, kite-phone 1.2.10, kite-system 1.5.7, kite-storage 1.3.3, plug-ins
  0.5.22:** Waydroid dropped (kite-android retired by kite-update), the on-screen keyboard's taskbar button, lock
  and login keyboard, key sounds and closing order, kite-rotate's turn animation, the camera upright on a turn,
  and KiteOS Phone's touch fix; each has its own section below ("KiteOS Android Subsystem: removed" onwards).
- **2.1.24 (2026-12-10), kite-shell 2.1.19:** App Centre showed a placeholder for KiteOS Android Subsystem: its
  KITE_EXTRAS icon (and every kite-android .desktop) is `waydroid`, which only Waydroid's own package ships. The
  KiteOS theme now draws `kite-android` (artwork/icons/kite-icons.py: a slate phone, green screen, 2 x 2 white app
  tiles; no Android robot or logo; inside the 108-unit frame's 27–81 box) with `waydroid` as its alias, so it shows
  before and after installing. Regenerated with `kite-icons.py ... --copies`; a fresh run equals the theme.
- **2.1.23 (2026-12-10), kite-shell 2.1.18 + kite-phone 1.2.9:** (1) the phone's sound stayed on the earbuds after
  switching to the speaker. scrcpy (static SDL 3.4.18) opens the default output by its name, so its stream carries
  `target.object = <sink>`; WirePlumber 0.5's lutils.checkFollowDefault would give it `target.node = -1` (follow the
  default, as PulseAudio did), but only when the linked target IS the default node, and KiteOS's smart filters
  (kite.headphones.input, kite.speaker.input) sit in between, so the check never matched; SDL itself never migrated
  (watched with pactl: the stream stayed pinned after the default changed). kite-shell ships
  /usr/share/wireplumber/scripts/kite/follow-default.lua (a select-target hook before
  linking/find-defined-target: an audio stream whose own target names the real default, via
  lutils.findDefaultLinkable, gets target.node -1 in the default metadata; skips node.link-group filters,
  dont-move, dont-reconnect and streams with a target already in the metadata) and
  wireplumber.conf.d/60-kite-follow-default.conf, which adds it as a WANT of policy.standard through
  wireplumber.components.rules (a profile "optional" entry loads nothing unless wanted; "required" would stop
  WirePlumber on a script error). Tried live: Buds → speaker → Buds, the phone followed both ways through the
  filters. Note `pw-metadata 0` lists only subject 0; use `pw-metadata -n default <id>`. (2) KiteOS Phone ›
  Phone settings › Connection › "Restart the phone link": `systemctl --user restart kite-phoned.service` through
  Gio.Subprocess (async), the button busy for ~3 s after; the bus proxy follows the new agent. Tried live.
- **2.1.17 (2026-12-09), audit follow-ups (owner's picks), kite-shell 2.1.16; built by four parallel helpers, each
  tried live by the owner:** (1) Screenshot records video: kiteapps/screenrec.py builds `setpriv --pdeathsig INT --
  wf-recorder [-g geometry] -c h264_vaapi -d /dev/dri/renderD128` (software `libx264 -p preset=veryfast -x yuv420p`
  only if VA fails in the first piece's first 5 s), `--audio-backend=pulse --audio=<sink>.monitor|<source>`, `-r 30` in
  Battery saver; Pause = SIGINT (piece-NNN.mp4 in a hidden ".<name>.parts" folder beside the target), Resume = same
  command, Stop joins with GStreamer `splitmuxsrc ! h264parse/aacparse ! mp4mux` (no re-encode; one piece is renamed);
  two StatusNotifierItems (Pause/Resume, Stop) on private bus connections while recording, plus the notification
  with Stop. wf-recorder 0.5 has no pause of its own. (2) Preview: Blur/Pixelate marks (coarse grid, ≥14 px cells),
  Straighten (−45..45°, largest upright rectangle), Warmth and Sharpen (per-channel LUTs, unsharp mask, no numpy),
  Filters; under ~820 px Rotate right and Flips leave the markup bar (Flips are in the right-click menu); see
  docs/PREVIEW.md. (3) Files: kitefiles/udisks.py (UDisks2 2.10 over D-Bus, the safety rule `drive_access`: the
  system disk and anything holding /, /boot, /boot/efi, /home, /usr, /var, live medium or active swap = Properties
  only; removable mounted only under /media = plain confirm; internal with nothing mounted = polkit admin + typed
  model name for destructive actions) and drivetools.py (Format drive/partition, Partitions window, New, Delete,
  Resize — FS then partition when shrinking, partition then FS when growing; greying from Manager.CanFormat/CanCheck/
  CanRepair/CanResize — Check and repair, Eject, Properties); the sidebar's Devices is a tree, unreadable drives show
  their reason. vfat resize needs libblockdev-tools' vfat-resize (not only libparted-fs-resize0t64); exFAT cannot be
  resized. Tried on the owner's Kingston stick (the KiteOS ISO on it, wiped with his yes). (4) Settings > Troubleshoot:
  kitesettings/journal.py (journalctl JSON, -b 0/-1, priority 3/4/7, app filter, search; system messages through
  `pkexec journalctl` once per read, org.kiteos.journal.policy auth_admin without keep: journalctl can also vacuum),
  report.py (zip on the desktop; Scrubber removes home path, names, host name, serials, MACs, SSIDs, machine id),
  problems.py (the views). (5) "Sign out" stops xdg-desktop-portal-gtk first (quick.before_session_end_command): the
  user manager outlives the session and the portal otherwise ends "failed" ("Error reading events from display:
  Broken pipe"); the safety screen's sign-out is unchanged. Depends added: wf-recorder, gstreamer1.0-plugins-bad,
  dosfstools, exfatprogs, e2fsprogs, ntfs-3g, libblockdev-tools; ISO lists: wf-recorder (desktop), ntfs-3g and
  libblockdev-tools (base). Secure Boot on the Fujitsu stays off (firmware in Setup Mode, and Debian's lockdown
  stops hibernation). Battery: nothing new runs while idle; recording costs one wf-recorder (hardware H.264, frames
  only on screen changes); the System log reads only on demand.
- **2.1.16 (2026-12-09), the audit after 2.1.15:** PipeWire, WirePlumber and pipewire-pulse still ran SCHED_OTHER,
  nice 0 with rtkit installed. PipeWire 1.4's module-rt asks org.freedesktop.portal.Realtime first and falls back
  to RealtimeKit only when the portal is missing; xdg-desktop-portal 1.20.3 answers "Realtime error: Could not get
  pidns for pid N: Could not fstatat ns/pid: Not a directory", so RealtimeKit is never asked (a throwaway
  `pipewire -c` with `rtportal.enabled = false` got nice -11 from RealtimeKit; with the portal, 0). Debian grants
  the limits to @pipewire (pipewire-bin's /etc/security/limits.d/25-pw-rlimits.conf); KiteOS accounts (Calamares
  defaultGroups, Settings' AccountsService CreateUser) are not in it. kite-shell 2.1.15:
  /etc/security/limits.d/25-kite-sound.conf gives uids 1000:59999 rtprio 95, nice -19, memlock 4194304 (Debian's
  values), applied by pam_limits in /usr/lib/pam.d/systemd-user, so only from the next start of the user's
  systemd manager (a restart; the manager can outlive a sign-out). module-rt then sets real-time directly, no
  portal or RealtimeKit needed. Not yet seen working on the device (needs the restart). The session-log filter
  also drops Wayfire's command plug-in lines "The option command/(repeatable_|always_|release_)?binding_X is
  neither specified nor has a default value" (it looks up every binding kind for each command at each reload;
  758 → 236 lines on the Fujitsu). Other audit findings (Secure Boot off on the Fujitsu, charge limit unset at
  87 % battery health, s2idle vs deep, an i915 intel_pps_vdd_on_unlocked warning, thermald's "Unknown group
  power", alsa-utils' 90-alsa-restore.rules GOTO) were reported to the owner, not changed.
- **2.1.15 (2026-12-09), the Fujitsu (chassis 32, detachable, Wacom touch + pen):** (1) touch did not turn with
  the screen: tablet.py maps touch/pen to the built-in output (`[input-device:NAME] output`) while rotating and
  wlroots 0.18 turns mapped touch/tablet input by the output transform (wlr_cursor.c apply_output_transform), but
  Wayfire 0.9 applies `output` only in refresh_device_mappings (a device or output added, and only once RUNNING),
  never on a config reload; plug-ins 0.5.18: kite-touch maps every touch and tablet device itself on
  reload_config_signal, input_device_added_signal and output_layout_configuration_changed_signal (and once after
  start). (2) No on-screen keyboard on detaching: intel-hid creates "Intel HID switches" (SW_TABLET_MODE) only at
  the first detach, after the shell looked; the chassis fallback (no keyboard) never fires because the AT keyboard
  always counts. kite-shell 2.1.13: tablet.SwitchScan watches /dev/input (inotify) when no switch was found at
  start and hands a new switch to SwitchWatcher (Part.switch_appeared). Neither was tried on the device before the
  release (no plug-in build tools on the Fujitsu; the owner chose to release directly). The first v2.1.15 tag's
  debs job failed (kite-touch.cpp needed <wayfire/input-device.hpp>); the tag was moved. Also in 2.1.15:
  mesa-vulkan-drivers on the ISO (kite-base list) and in kite-shell 2.1.14's Depends (owner: Claude desktop logged
  that Vulkan would not start; ~131 MB), rtkit (RealtimeKit for PipeWire's audio threads) and at-spi2-core (the
  accessibility bus), the owner's "include everything". kite-session passes the session's output through a
  named pipe and one grep that drops Wayfire 0.9 / wlroots 0.18's harmless floods: "Cannot map device ... not
  found in this cursor" (Wayfire's refresh_device_mappings tries every keyboard and switch) and "A configure is
  scheduled for/sent to an uninitialized xdg_surface/wlr_layer_surface_v1" (Wayfire configures before the first
  commit). Fixing those in Wayfire itself would need a patched Wayfire.
- **2.1.14 (2026-12-09):** KiteOS Phone removed (App Centre, purge at 00:57) left kite-phoned running from its
  deleted files and the Phone tile in Quick settings (it showed for any paired phone; the pairing stays in
  ~/.local/state/kite/phone). kite-phone 1.2.3: DEBIAN/prerm stops every signed-in user's agent on
  remove/deconfigure (`systemctl --user --machine=USER@.host stop`), DEBIAN/postinst try-restarts a running one
  after an install or update (nothing did; it kept the old code). kite-shell 2.1.12: phonelink.paired (used by
  the taskbar and Quick settings) also needs /usr/lib/kite/phone/kite-phoned.
- **2.1.13 (2026-12-09):** at the owner's word ("better for app streaming via Wi-Fi capped as before") kite-phone
  1.2.2 drops 2.1.9's Wi-Fi levels (WIFI_LEVELS / wifi_level, up to the cable's 60 fps / 16 Mbit/s / 256 kbit/s)
  and restores the 2.1.8 Wi-Fi rules: the power mode's 30 fps (20 on a poor link: under 20 Mbit/s or 5 % loss),
  2-6 Mbit/s from a tenth of the phone's sending speed, never over the mode's most (4 in Balanced, 8 on mains),
  2 less on a jittery link (over 100 ms or 2 % loss), sound 128 kbit/s (64 poor). The cable keeps 60 / 16 / 256,
  Battery saver 15 fps / 2 Mbit/s; the jitter buffer and the measuring before each window are unchanged.
- **2.1.12 (2026-12-08, late night):** the Sharp Sense 10 on the Fujitsu's USB-C port stayed on Wi-Fi with the
  cable in. Three causes: (1) the port gives 3 A and the phone says "AC powered", so the companion's onUsb (battery
  EXTRA_PLUGGED) called it a charger and kept USB debugging off; companion **1.0.28** also counts the sticky
  `android.hardware.usb.action.USB_STATE` connected + configured (only a host configures the phone's USB) and
  looks again 5 s after plugging in (MIN_VERSION 28); (2) TLP's USB autosuspend (2 s) kept dropping the phone off
  the bus (udev add/remove every 2-3 s, adb offline/authorizing): kite-system 1.5.5 sets `USB_EXCLUDE_PHONE=1`
  (TLP keeps MTP/adb/PTP devices awake); (3) kite-phone 1.2.1: when the phone's serial changes (Wi-Fi to cable or
  back) the sound scrcpy, the events stream and the clipboard bridge restart on the new one (they stayed on
  Wi-Fi and the sound stuttered), and the sound has `--audio-output-buffer=10`. Diagnosed with `udevadm monitor`
  and the phone's logcat (`UsbFfs: connection terminated`, `libusbconfigfs`).
- **2.1.10 (2026-12-08, night):** companion **1.0.27** pinned (MIN_VERSION 27). kite-phone 1.2.0
  (`kitephone/extras.py`, `library.py`, `pages.py`): the phone's notifications as KiteOS notifications (the
  companion is a NotificationListenerService allowed over adb with `cmd notification allow_listener`; one idle
  `adb exec-out content read --uri .../events` carries a JSON line per notification and each ringer change;
  closing a card here dismisses it on the phone, its no-typing buttons press the phone's); the clipboard both
  ways (the companion's ClipBridge run as adb's shell by `app_process` from its APK, plus `wl-paste --watch`;
  echoes and password-manager copies are not sent); Ring / Vibrate / Mute set by the shell's `cmd audio
  set-ringer-mode` (an app's silent turns Do Not Disturb on; the shell's is a plain mute) and vibrate while
  connected (the companion puts the ring back itself when the computer goes); Phone app tabs Apps / Photos /
  Files / Manage (photos and app lists read through the companion's provider, files listed with `stat`, moved
  with adb pull/push; drags out copy into ~/.cache/kite/phone first; GTK list rows get no clicks of their own:
  presses, right-clicks and drags go through the list); several phones, one in use (settings "active",
  `SetActivePhone`, the agent lists the active phone first so the taskbar and Quick settings follow it). The
  companion shows the KiteOS lock at once on connect, holds a dim screen lock while connected so Android's
  timeout never locks the phone, closes the lock on disconnect. kite-shell 2.1.10: Phone tile and Phone page in
  Quick settings (the link on/off; choose the phone); notification cards on the OVERLAY layer (TOP under a
  full-screen app) and never hidden for a pop-up; a replaces_id from before a shell restart no longer
  overwrites another app's notification in the list (the agent also forgets its ids when the notification
  service changes hands). Found on the way: the phone status read failed whenever nothing played (grep's exit
  code; the command now ends with `true`); the phone is reachable under two adb names and the agent moves
  between them, so the Phone app's pages keep the same phone across names. Battery: three idle processes while
  a phone is connected (events, clipboard bridge, wl-paste), none with the phone away or Phone off. Not tried
  on the phone: a notification's buttons, closing one here, install / uninstall / Save APK in Manage.
- **2.1.9 (2026-12-08, evening):** companion **1.0.26** pinned (MIN_VERSION 26: wallpaper provider, MIRROR
  broadcast). kite-phone 1.1.2: the phone's sound is one scrcpy of its own for the whole connection
  (sessions.sound_args, retried every 30 s while the phone is locked); the phone drawn with its wallpaper and a
  click (or Start's "Phone screen", `phonectl screen`) mirrors its own screen with the lock away (MIRROR on/off);
  now playing from `dumpsys media_session` with the status (MediaKey; a closed window pauses its own music);
  Wi-Fi levels up to the cable's 60 fps / 16 Mbit/s / 256 kbit/s (sessions.wifi_level), the link measured
  just before each window with low-latency Wi-Fi on; protected (DRM) videos: a logcat watch on InputDispatcher
  sees DROP_INPUT, the app's task moves to display 0 (`am display move-stack`, lock away) and back when its
  window is no longer SENSITIVE_FOR_PRIVACY (checked every 2 s, 15 min at most); fps from `--print-fps` (scrcpy
  run by `stdbuf -oL`: its stdout into a pipe was 4 KB-buffered). kite-shell 2.1.9: taskbar drag to arrange
  (taskbar.arranged_pins), now playing in Quick settings, Screenshot on Area. Plug-ins 0.5.17: no fit switch on
  the mirrored screen. Battery saver caps phone windows at 15 fps / 2 Mbit/s whatever the link.
- **Released 2026-12-08:** KiteOS **2.1.5** (kite-phone 1.1.0 with companion 1.0.25 pinned, kite-shell 2.1.5,
  plug-ins 0.5.16; the first tag's tests failed on curl and a 0.5.15 check, it was moved twice before it
  passed) and **2.1.6** (kite-phone 1.1.1: a window closed here closes the app on the phone, `am stack
  remove`). Afterwards the Fujitsu was **put back to 2.1.4** at the owner's word: kite-shell 2.1.4, plug-ins
  0.5.15, kite-phone purged with its pairing, settings, adb keys and the five packages it pulled in; the
  phone's companion and its pairing entry are for the owner to remove on the phone. Next: update the
  Fujitsu with `kite-update` to 2.1.6 and pair again. Open: draw KiteOS's own network-cellular-* icons
  (they come from Adwaita now); Phone Link Photos/notifications tabs; a 5 GHz link for smooth streaming.

- **2026-12-08 round (Fujitsu, Infinix HOT 60 Pro+, Android 16; kite-phone 1.1.0 still unreleased):**
  - Status: `GetPhoneStatus` (battery, Wi-Fi, mobile, link; `kitephone/status.py`), shown as an Android-style
    pill beside the phone's name in the Phone app and as a row at the top of Quick settings (kite-shell 2.1.5,
    hidden when not connected); read only while one of them is open.
  - Launch window `kite-phone-splash` at the app window's size; the app's window takes its place (Wayfire IPC).
  - Reconnect: the phone's last address is remembered; an away phone is looked for after 3 s, then every 15 s,
    by announcement and address; **Reconnect** button / `phonectl reconnect`. A restarted adb server did not
    hear the announcement again (Wireless debugging stayed on).
  - Cable: USB debugging is switched on over Wi-Fi (`adb_enabled`), so plugging in moves to the cable;
    *Use the cable when it is plugged in* and **Switch to Wi-Fi** (`adb tcpip`) in the Phone settings.
  - Streaming adapts per window (`sessions.stream_profile`, `audio_settings`): H.265 where the phone has a hardware
    encoder (fallback H.264), 30 fps on Wi-Fi, bit rate from the link speed, buffer = measured jitter (6 pings),
    audio 64/128 kbit/s; cable 60 fps, 16 Mbit/s, 256 kbit/s. Companion 17+ holds a low-latency Wi-Fi lock while
    streaming. The busy 2.4 GHz network (duplicate packets) is the main limit.
  - Display: the phone's own screen (1080x2400/420) with the video scaled by `--max-size`, no `--flex-display`:
    apps like TikTok size themselves by the main screen, and another density made them 2-2.5x too big.
    `SDL_VIDEO_WAYLAND_SCALE_TO_DISPLAY=1`: windows in real pixels (they were stretched 125 %).
  - Up/Down: Android gives keys injected by scrcpy to no accessibility service, so the companion's key filter
    never fired; compositor plug-in **kite-phone-keys** (kite-wayfire-plugins 0.5.16) turns them into a wheel
    step in phone windows; the **Back** button kite-decor now draws on a phone window's title bar ends there as
    a right click (scrcpy's Back). The phone's icon sits in the taskbar's status pill (kiteshell/phonelink.py,
    dimmed while away; no polling). Built on GitHub, not yet tried.
  - Companion (iwankurnia/kite-phone-companion, Compose + Material 3): **1.0.25 released** and pinned in
    `scripts/phone-tools.conf` (MIN_VERSION 25); KiteOS 2.1.5 ships kite-phone 1.1.0 with it.
- **Later on 2026-12-08 (same machine):**
  - Each phone app **follows its window** by default (`--flex-display` at the phone's density scaled to the
    window: 432 px at 168 dpi = the phone's 411 dp) or keeps **the phone's own size** (the earlier way, for
    apps like TikTok). Per package in `~/.config/kite/phone-fit`; the switch on the title bar (kite-decor,
    left of minimise) runs `phonectl fit APP-ID` → `ToggleFit`, which reopens the app. Back on the title bar
    works since kite-phone-keys sends its right click after the click on the bar is over (an idle call);
    kite-decor decides Back again when the app id comes after the frame. Plug-ins 114ad2a installed here.
  - Taskbar: the phone left of Wi-Fi only while connected, with its response time (one ping every 30 s while
    connected, "USB" on a cable); taskbar and Quick settings never start the agent (DO_NOT_AUTO_START).
  - Loading window: kite-decor's bar drawn in GTK (Back, title on the left).
  - Start: sticky section titles (pinned copy over the list, full width, line and soft shadow), 10 pt bold.
  - Companion 1.0.21-1.0.23: **debugging on demand** (USB and wireless on at a remembered Wi-Fi, a computer's
    USB cable or the tile; off when no computer comes within 15 min, 10 min after it lets go, or with no Wi-Fi
    and no cable); several icons in one read (`icons/a+b+...`; the agent falls back to one a read).
    The off path is being tried on the Infinix (2026-12-08, 03:20-03:50): reading the companion's state
    reopens debugging, so a test must not read it.
  - Phone app laid out like Windows 11's Phone Link: the phone in a column at the left (drawn phone, name,
    status, link, Reconnect, apps open here, Phone settings), its apps at the right. Photos and notifications
    as tabs are the next step, not started.

- **1.1.0 (owner, 2026-12-07): scrcpy and adb inside the package.** `scripts/fetch-phone-tools.sh` (run by
  `build-packages.sh`) fetches the release pinned in `scripts/phone-tools.conf`, checks its SHA-256 and puts
  adb, scrcpy, scrcpy-server, the licence files and a README into `/usr/lib/kite/phone/tools` (gitignored). The
  package is amd64 now. Gone: `kite-phone-tools`, its polkit action, the Phone app's Install page and
  `phonectl install-tools`. `build.sh` keeps kite-phone off the ISO (live-build installs everything in
  `packages.chroot`; the 2.1.4 ISO still carries kite-phone 1.0.0). scrcpy's adb is Google's prebuilt
  platform-tools binary, redistributed as scrcpy's own release does. App Centre cannot list kite-phone (it reads
  AppStream); installing is the .deb from the release, then kite-update keeps it current.

Android phone apps as KiteOS windows through scrcpy. Plan, decisions and status:
[phone/PLAN.md](phone/PLAN.md) §3b. User guide: [phone/USING.md](phone/USING.md). The companion APK project is
`Code\Personal\kite-phone-companion` on the Windows laptop: version 2, not in git yet.

- **Tested:** in the VMware VM against the Android 17 emulator. Locked phone kept awake, screen-off, keyboard,
  launchers following the connection, settings page. 75 unit tests pass. Not yet tried on a real phone or on
  the Fujitsu.
- **Battery:**
  - Computer: while a phone is paired, the agent (one Python process) and an idle adb server stay running.
    adb reports device changes; nothing polls.
  - Keep-awake: one adb call every 2 minutes per phone with windows open.
  - Windows: scrcpy decoding, at 15 fps and 2 Mbit/s in Battery saver.
  - Phone: video encoding, and the screen stays awake. "Turn off the phone's screen" keeps the panel dark.
  - Measured on nothing real yet; only the device can tell.
- **Known issues:**
  - On VMware's vmwgfx, Wayfire/Xwayland refuses scrcpy's dmabufs. The agent uses Mesa's software OpenGL there
    (`sessions.py`, the GPU driver table).
  - Android Studio's adb competes for a USB phone.
  - The phone's power button puts it to sleep, and the windows go black.
  - After a phone restart nothing opens until the first unlock; the agent says so.

## KiteOS Android Subsystem: dropped again (2026-12-18 evening, 2.4.3, not released)

The owner uninstalled it from the Fujitsu after the first real set-up and an ARM try (TikTok still "not supported" in
Aurora: its anonymous sign-in keeps the device profile from before ARM), asked for the leftovers to go, then "also drop
kite-android". Done as on 2026-12-10; the code (kite-android 1.2.1, the held builds, the window-service patches, the
tests, docs/android) is in git at tag **v2.4.2**; the sections below describe it.

- **kite-system 1.5.13:** `RETIRED = {"kite-android": ...}` again, `EXTRAS` without it; `retire()` purges it together
  with the nine held packages still present (`HELD` stays, now "what a retired part ran on"), then what --add brought,
  the backports source, the leftovers and its cached files. `--remove kite-android` is still accepted (retired parts),
  `--add` refuses it. Held packages are no longer offered as new or in Debian's place (`NEEDED_BY`/`TAKES_PLACE_OF`
  no longer take them).
- **kite-update --remove clears its cache (kite-system 1.5.13):** `forget_cached` takes the part's and its held
  packages' files out of `/var/cache/kite-update/current` (and their checksum lines) once dpkg no longer knows them;
  `retire()` does it also for a part removed before it retired (the Fujitsu's App Centre removal left 1.9 MB there).
  The test helper `ku_py` now sandboxes `CACHE` and `LEFTOVER_ROOT` too (it had reached the real cache; refused as a
  normal user).
- **Back to the 2026-12-10 state** (files restored from 7fff154): kite-storage 1.3.11 (App Centre), kite-shell 2.1.64
  (polkit agent name, kite-android/waydroid icons gone), kite-phone 1.3.21 (no Waydroid filter in adb.py),
  build.sh / build-debs.sh / build-packages.sh / build-patched.sh (nothing patched), .gitignore, tests/run-all.sh.
  Removed: packages/kite-android, patches/ (all of it), scripts/android-packages.list, scripts/build-android-windows.sh,
  docs/android, tests/shell/test_android.py. Kept: the workflow's "~" renaming (2.4.1) and kite-update's name handling.
- **The Fujitsu, cleaned by hand the same evening:** the ten cached .debs and their checksum lines; `binder_linux`
  stays loaded until a restart (it cannot be unloaded). Kept: android-udev-rules and android-sdk-platform-tools-common
  (kite-phone's adb), the installer's trixie-backports lines in /etc/apt/sources.list.
- **Tested:** tests/test-system.sh 420 passed, the 7 usual failures of this machine (root, theme copies); shell tests
  of polkitagent, phone agent/extras, icons with the sandboxed stand-in runner.

## KiteOS Android Subsystem: a set-up's download pauses with its window (2026-12-18, kite-android 1.2.1, not released)

Owner, after the first real set-up on the Fujitsu (from 2.4.1): "when download this, pause it when I close the window and
continue it when I reopen the window".

- **Window open or closed:** kite-androidd watches the session-bus name the Android Subsystem's window owns
  (`org.kiteos.AndroidSubsystem`, the Gtk.Application id; `MANAGER_ID`, `Gio.bus_watch_name_on_connection`). Only a
  window that was open can close: the agent may start first (App Centre, androidctl, a moved variant) and then hears
  "vanished" at once. No polling: D-Bus name-owner signals only.
- **Pausing:** the agent cannot signal the root helper (pkexec), so it makes `$XDG_RUNTIME_DIR/kite-android/setup-pause`
  (`paths.pause_file`); `helper.download` looks for `/run/user/<PKEXEC_UID>/kite-android/setup-pause` before it
  connects and after every 1 MB block, raises `Paused`, keeps the `.part` and exits 75 (`helper.PAUSED`, step
  "paused"). Only downloads pause (Android's images, its apps, Update, ARM); unpacking and `waydroid init` carry on,
  so a window closed then pauses at the next download, if any.
- **Remembered:** `paused_setup` in ~/.config/kite/android.json (args, erase, start_after, last progress); `Status`
  has `paused`; the state goes back to unset (or stopped for a paused Update), so the agent still ends when idle.
  The window shows the set-up page for it ("Download paused: Android, 143 MB of 847 MB.") instead of Set up Android.
  The window's opening carries it on (`resume_setup`, the same arguments; the Range resume continues the .part).
  A quiet notification says it paused. Another Setup/Update/Erase replaces a paused one.
- **Password:** polkit's `auth_admin_keep` asks again if the window reopens after 5 minutes; refused = the record is
  cleared and Set up Android carries on from the .part anyway.
- **Battery:** nothing new runs; the helper's check is a stat per downloaded megabyte.
- **Tested:** tests/shell/test_android.py (4 new: download pause and resume from the .part, the helper's exit,
  the agent's pause/remember/resume through a new agent, a window closed with no set-up). Run with a sandboxed
  stand-in runner (no pytest on the Fujitsu): 86 passed, `test_manager_pages_draw` fails the same without the change
  (the real Android Subsystem window was open, so the test's app was a remote instance). NOT tried on the device yet.

## KiteOS Android Subsystem: everything it runs on held by KiteOS (2026-12-18, branch `wip/kite-android`, NOT released)

Owner: "include waydroid and other component that in kite-android to kite os repo, since we dont want new release
will break the one that we've work on"; then also lxc and bindfs.

- **Held packages** (`scripts/build-patched.sh`, list in `scripts/android-packages.list` and kite-update's `HELD`):
  Debian's source at the version tried, fetched from snapshot.debian.org by the SHA-1 of each file in
  `patches/<source>/SOURCE` (snapshot keeps every version for good), built as kite-* packages that Provide, Conflict
  with and Replace Debian's: kite-waydroid, kite-python3-gbinder, kite-libgbinder1, kite-libglibutil1 (all from
  trixie-backports), kite-lxc, kite-liblxc1t64, kite-liblxc-common, kite-bindfs, kite-libfuse2t64 (trixie). Built in
  order, each one's -dev packages installed for the next. Not on the ISO (build.sh removes them). `fuse` itself is
  fuse3's, part of every KiteOS install, so not held.
- **kite-update (kite-system 1.5.11):** `--add kite-android` fetches the part and all nine from the same release and
  installs them in one apt call (refuses if one is missing); updates keep them (NEEDED_BY); `--remove` purges them
  with it. They take the place of Debian's packages (TAKES_PLACE_OF) only where kite-android is installed, never a
  person's own lxc or bindfs. BACKPORTS is empty; `drop_old_backports` (in `finish`) takes away the backports source
  and pin an earlier `--add` wrote, once the held packages are in; only files carrying kite-update's own mark.
- **kite-android** depends on the nine by name (>= the held versions).
- **Window service source:** never in the repository (no licence, and the repository is public). The build fetches
  the pinned commit from the author's repository; `scripts/build-android-windows.sh --vendor` makes a local copy in
  `third_party/waydroid-app-displays/` (git-ignored), which the build then prefers, so a computer that has built it
  once keeps working if the author's repository goes. On 2026-12-18 the copy was committed while the repository was
  private for a few hours; the owner then chose public releases from this repository again, and `wip/kite-android`
  was rewritten so that no commit has it (a separate public releases repository, kite-os-releases, was tried the
  same afternoon and dropped).
- **Audio:** the microG step sets Android's `sound_effects_enabled` to 0; with the restart after it, Android's audio
  stands by when nothing plays (measured: before, its stream ran all the time, audio service ~27 % of a core and
  PipeWire ~12 %; after, no stream at all).
- **Hidden-screen pages:** `patches/android-windows/02-hidden-screen.patch` (see its header): visible standard
  tasks on display 0 are moved (`moveRootTaskToDisplay`) to their app's window or a new one, on the task events
  the service already gets; off while Waydroid shows display 0 itself (`waydroid.active_apps`), or with
  `persist.waydroid.hidden_screen_windows=false`. Logs under `waydroid-app-displays`, "hidden screen".
- **Tried in the VMware VM (2026-12-18):** a normal kite-update from the installed 1.5.11 against a pretend release
  built from the local .debs (`/root/update-local.py`): the first pass installed kite-system and kite-android, the
  re-run swapped all nine Debian packages for the held builds, said "Debian's backports are no longer used",
  removed the backports pin; the three services stayed off; Debian's leftover "rc" entries purged with the
  kite-* builds' settings files intact (now done by `purge_replaced`). Android on kite-waydroid: Aurora in its
  window; `am start` of Settings on display 0 got its own window in 0.1 s ("moved task 39 to display 3"); no
  Android sound stream in PipeWire. Shell suite 2761 passed on a clean copy.
- **Fixed in 2.4.1 (kite-system 1.5.12, 2026-12-18):** the first real `--add` (App Centre, the Fujitsu, from
  2.4.0) failed with "kite-waydroid_1.6.3+ds-3.bpo13+1+kite1_all.deb: checksum does not match". GitHub turns "~" into
  "." in a release file's name, while kite-packages.sha256 kept the build's `3~bpo13` names; the bytes matched. Also
  latent: `plan` compared the served `3.bpo13` with the installed `3~bpo13`, which dpkg sorts as newer, so every
  update would have offered the held packages again. kite-update now keys the sums by the served name (`asset_name`),
  `file_version` maps "~" to ".", and `plan` compares in that form; the workflow names the files that way before
  hashing. All ten files of 2.4.0 verified with the fix (download and checksum, no install).
- **Not tried:** `--add` of the held packages from a real release, CI's build of them (build-debs.sh in the
  workflow's container), the ISO build leaving them out, a real computer.

## KiteOS Android Subsystem: back, with KiteOS windows (2026-12-18, branch `wip/kite-android`, NOT released)

The owner dropped it on 2026-12-10 and asked for it back on 2026-12-18 ("yes, bring kite-android back on a separate
branch"), after a day of tests on the Fujitsu. Decisions: [android/PLAN.md](android/PLAN.md#decisions-2026-12-18). The
section below this one describes the parts that did not change; tests and measurements of the day are in
`~/Project/Personal/kite-android-test/NOTES.md` on the Fujitsu.

- **Packages:** kite-android 1.2.0; kite-system 1.5.11 (`--add` offers it and writes the backports source again,
  `RETIRED` is empty but stays); kite-storage 1.3.10 (App Centre); kite-phone 1.3.20 (never takes Android for a phone);
  kite-shell 2.1.63 (icon, in the 2026-12-15 style).
- **App windows** (`kiteandroid/windows.py`): a service inside Android gives each app a display and a Wayland window.
  `prepare` (root, before every start) puts it into Waydroid's overlay (`vendor/kite`, `vendor/etc/init`), so an updated
  package takes effect at the next start. Android's init copies the library to `/data/kite-android`. The agent sends
  `launch PACKAGE [action=A data=URI] -- TITLE` to `control.sock` there; no answer within 12 s: Waydroid's own window.
  App info and store links open in a window too. `multi_windows` is `false` with the service (in Waydroid's
  multi-window mode video areas are empty), `true` without.
- **The service has no licence** ([patches/android-windows/README.md](../patches/android-windows/README.md)): run
  `scripts/build-android-windows.sh` before `scripts/build-packages.sh`. A .deb with it must not go on a public release;
  build.sh and the release workflow do not build it, so a release made as today has Waydroid's own windows.
- **With microG**: pins for microG 0.3.18, its companion, GsfProxy and Aurora Store 4.8.4 in `images.conf`; installed at
  the first start, then `kite-android-run microg` grants a fixed list of permissions.
- **Measured on the Fujitsu** (i5-1145G7, Iris Xe; Waydroid 1.6.3 with these images and this service, before they were
  in the package): Android ready in 10.6 s; pause and wake 25 ms each, 0 % while paused; about 1.0-1.3 GB; YouTube in its
  window 30.0 fps, 76-84 % of one core for all of Android; a still app 1.6 %. Battery: the rule did not change, nothing
  runs without an open window; watts not measured.
- **Tested:** tests/shell/test_android.py (63), both suites with the same failures as v2.x. The service's windows, App
  info and a store link through this branch's `windows.py` on the Fujitsu.
- **Battery, the service's own cost:** while Android runs it looks at Android's task list every 3 s
  (`kTaskPollMs` in waydroid-app-displays) to close windows whose app ended; nothing when Android is paused or stopped.
  Video is decoded in software (OMX.google.*, about a third of a core of the 76-84 % above): no VA-API in this image.
- **Who gets KiteOS windows:** the first account only (Android's system user, uid 1000, owns the service's socket);
  others get Waydroid's, and the Android Subsystem says so (`windows` in Status: kiteos, missing, account).
- **Follow-ups done the same day (audit, 2026-12-18):** kite-update clears Waydroid's leftovers after `--remove`
  (`LEFTOVERS`, `clear_leftovers`, only once their Debian package is gone, a tree only when it holds nothing but
  Python cache); adding microG to Android only keeps the images (`pins.same_images`); the set-up's apps are recorded
  per person and pinned updates installed at the next start (`pins.due_apps`, `apps` in installed.json and in
  ~/.config/kite/android.json); the window kind shown in the Android Subsystem; App Centre text; build-packages.sh says
  which kind it builds; the release notes (folded into `docs/release-notes/2.4.0.md`); tests for all of it, the
  Android Subsystem's pages and the splash.
- **Changed the same day (owner, after the VM run below):** With microG is the only choice (`pins.OFFERED`); Android
  only and With Google Play are no longer offered or pinned (GAPPS image, F-Droid), and a computer set up with one
  moves to With microG at the agent's next start (`migrate_old`, password once; Android only keeps its apps, Google
  Play's are erased). The microG set adds **Morphe** 2.11.0 (`app.morphe.manager`, GPL-3.0, patches YouTube, YouTube
  Music and Reddit on the device; its patching JVM has x86_64) and Morphe's own microG (**MicroG-RE** 7.6.2,
  `app.revanced.android.gms`, which the patched apps need); not F-Droid. The `microg` step also turns on Google
  device registration and Cloud Messaging on both microGs (their settings providers, `content update` as root)
  and takes both off the battery limit; Android then **restarts once** (microG's wiki). `pins.due_apps`: an app this
  person's Android has no record of is installed (it used to be recorded as there, which meant adding microG to
  Android only, a second account and newly pinned apps never got the apps). **Restart** beside Stop and
  `androidctl restart`: stops Android, starts it again with the apps (and Android's own screen) that were open or
  being opened; with none open it only stops. KiteOS's password dialog names the agent "Android Subsystem"
  (kite-shell `polkitagent.KNOWN`).
- **Fixed the same day:** a stop's 30 s kill timer was never cancelled and killed the next Android (every Restart);
  an Android that ended while starting left its 7-minute ready timer, which then stopped a later Android with "did not
  start in time"; dropped opens (Stop, ARM switched on while starting) left their splashes up for 7 minutes.
- **Tried in the VMware VM (2026-12-18, the installed KiteOS 2.3.27 VM, software graphics, Intel host):** the add
  through kite-update's own `extra()` with the local .deb served in place of GitHub (backports pin, the three
  services off); set-up With microG from the Android Subsystem; the overlay and init file as `prepare` writes them;
  Aurora in a KiteOS window (title bar, tablet layout); start 52-58 s; an upgrade over a running Android (agents
  restarted, container stopped, not frozen); Update Android fetching MicroG-RE and Morphe and installing them at the
  next start; all four microG switches on; Restart (stop 2 s, back in 56 s with Aurora's window); the move from Android
  only (apps and data kept, all six apps given, one restart). Seen: Morphe's launcher appeared only after Android
  ran a while.
- **NOT tested yet:** set-up from App Centre's button (it fetches from a release, and none has 1.2.0 yet), a move
  from With Google Play (erases), Morphe patching an app, sign-in or push through microG, pausing with the new
  windows over time, a second account; touch, pen, games in play, AMD, a real computer's graphics.

## KiteOS Android Subsystem (2026-12-09, 2.x, opt-in package `kite-android`)

Android 13 (LineageOS 20) apps as KiteOS windows through Waydroid 1.6.3. Planned with the owner the same day
(decisions in [android/PLAN.md](android/PLAN.md), user guide [android/USING.md](android/USING.md), release-note
[release-notes/2.1.18.md](release-notes/2.1.18.md)). Built on the Windows laptop (commit a08e344 on v2.x) and
**released in 2.1.18** (2026-12-09); tried in the VMware test VM only, not yet on a real computer. Copy and paste
between Android and KiteOS (Waydroid's clipboard through `pyshim/pyclip.py`) is built but was not tried end to end,
so the release note leaves it out.

- **Package:** `packages/kite-android` (1.0.0): the agent `kite-androidd` (user service, D-Bus
  `org.kiteos.Android1`, ends after 2 idle minutes), the manager `kite-android` ("Android Subsystem"),
  `kite-android-splash`, `androidctl`, two root helpers behind pkexec (`kite-android-setup`: download, checks,
  `waydroid init`, erase, change; `kite-android-run`: prepare, share, release, android-id) with their polkit
  actions, `pyshim/pyclip.py` (Waydroid's clipboard through wl-clipboard). The postinst disables Debian's
  `waydroid-container.service` (and lxc-net/lxc-monitord on a fresh install with no other LXC containers; lxc.service
  is a oneshot and stays); the preinst diverts Waydroid's own `Waydroid.desktop`; `binder_linux` gets
  `devices=binder,hwbinder,vndbinder` from `/etc/modprobe.d/kite-android.conf`.
- **kite-update 1.5.6:** `--add kite-android` adds trixie-backports for Waydroid's packages only (APT pin 500 for
  them, -1 for everything else; if the computer already has backports, as Calamares installs do, only the pin is
  written), records what it added and `--remove` purges exactly that and takes the source away again. A failed
  `--add` also takes it away. `has_suite` reads one-line and deb822 sources and skips `Enabled: no` stanzas.
- **Also changed:** App Centre (kite-storage 1.3.2) offers it under KiteOS extras; kite-phone ignores Waydroid's
  adb device (`adb.py`); `build.sh` builds it but no package list puts it on the ISO.
- **Images:** pinned in `/usr/share/kite/android/images.conf` (URL, size, SHA-256 from Waydroid's OTA feeds;
  F-Droid 2.0.3 from F-Droid's index). To move to newer images, follow the comment at its top.
- **Window behaviour (Waydroid's, read from its hwcomposer source):** each app task gets an `xdg_toplevel` as big
  as Android's display, maximised by Waydroid, transparent outside the app, with the input region limited to the
  app plus 15 px (Android 13 and later). Clicks beside the app reach the window behind it (checked in the VM).
  Android draws its own caption (Back, minimise, maximise, close) instead of KiteOS's frame. The agent focuses an
  already-open app's window through Wayfire's IPC when it is opened again, because Wayland windows cannot raise
  themselves. Opening **Open Android** (the full UI) closes the separate app windows; that is Waydroid's design.
- **Shared folders:** bindfs mounts over `/data/media/0/<folder>` made by `kite-android-run share` **after**
  Android is ready (mounts made before the container starts are invisible to apps: Android 13's MediaProvider reads
  through vold's `/mnt/pass_through` bind, and only later mounts propagate). Files Android saves are owned by the
  user, `--create-with-perms=u=rwD,go=rD`.
- **GPU:** by detection (`gpu.py`): software (Android reports ANGLE over SwiftShader) on VMware's vmwgfx, on
  NVIDIA and with no render node; otherwise the render node Waydroid would pick, preferring the chip that drives
  the built-in screen (`boot_vga`) so a second chip can sleep. Only software was tried (VM).
- **Tried in the VMware VM (2026-12-09):** `--add` through kite-update (backports already there: only the pin);
  set-up of Android only through the GUI (about 11 min at about 2.5 MB/s; images 1.83 GB + 0.56 GB, the download
  cache cleared afterwards); first start ready in about 30 s (60 s another time), F-Droid installed; an app opens
  from paused in about 0.84 s; closing the last window paused Android within about 12 s; installing an APK from
  stopped 46 s with the launcher and icon in Start and on the taskbar; Android's network works; shared folders both
  ways; raising an open app; clicking through beside an app. Start has the installed apps (F-Droid) with their
  icons, Exec `androidctl open PACKAGE`. Memory with F-Droid open: about 1.8 GB used of the VM's 3.9 GB
  (system_server 341 MB, systemui 314 MB, launcher3 314 MB, F-Droid 290 MB, settings 207 MB, surfaceflinger
  196 MB). Disk: the images 2.3 GB in /var/lib/waydroid (via /var/lib/kite/android/images), Android's data
  about 250 MB.
- **Timers, measured in the VM:** last window closed → paused after 12-13 s (45 s when the app was opened less
  than 45 s before: the launch grace) → stopped 5 min later (17:18:04 → 17:23:02); in Battery saver stopped 60 s
  after pausing. While paused the container's cgroup used 0 µs of processor in 30 s (`cgroup.freeze` 1). Android
  only set-up from a fresh add: 15 min, first start ready in 26 s with F-Droid installed by itself. Once, in an
  earlier run, Android was woken 175 s after pausing and did not stop; a debug run
  could not repeat it (screen off, screen on and mouse moves do not wake it). Watch for it on a real laptop.
- **Change, Register, Erase, Remove (VM):** Change to With Google Play: 16.5 min (1.2 GB download, the vendor
  image kept), first start 2.7 min, Google Play opens in its own window at "Sign in". Register… wakes Android
  just to read the Android ID (`android-id` request; it pauses again afterwards) and opens the dialog by
  itself; registering with a real Google account was not done. Erase: apps, data and Start entries gone, the
  image kept. Remove: `kite-update --remove kite-android` purges the package, what `--add` brought (bindfs,
  libfuse2t64, libgbinder1, libglibutil1, liblxc-common, liblxc1t64, lxc, python3-gbinder, waydroid), the
  backports pin, the diversions, every user's Android data and the images. Fresh `--add` afterwards: Waydroid's
  container service, lxc-net and lxc-monitord disabled; lxc.service (a oneshot) left.
- **Found and fixed in the VM:** the postrm stopped half-way under `set -e` (a loop ending in a false `&&`
  test), so dpkg left kite-android as "config files"; `kite-update --remove` then said "not installed" and left
  Waydroid installed. Fixed in the postrm (and a sandboxed postrm purge test), and kite-update's remove now
  purges a package dpkg still knows in any state (`present()`) and always finishes what `--add` recorded. The
  root helpers wrote `__pycache__` into /usr/lib/kite/android, which kept the folder after a purge: they now set
  `sys.dont_write_bytecode` and the postrm removes any left.
- **Battery:** nothing of Android runs with no Android window open: the container is frozen (cgroup freezer, no
  CPU) 10 s after the last window and stopped 5 min later (1 min in Battery saver), so its about 1.8 GB is freed.
  The agent waits on Wayfire's view events (no polling) and ends 2 minutes after Android stops. Android apps never
  run or notify in the background; that is the trade the owner chose. lxc-net (dnsmasq on lxcbr0) is switched
  off on fresh installs; Waydroid brings its own network up only while Android runs. While an app is open the
  cost is Android itself (about 1.8 GB of memory, and the processor for its rendering, in software on unknown
  chips); only a real laptop can tell the watts.
- **Known issues:**
  - Closing the full Android window once (of three tries) crashed Waydroid's hardware composer
    (`xdg_toplevel_handle_close`, null mutex in `hwcomposer.waydroid.so`), and SurfaceFlinger and system_server
    with it; Android came back on FallbackHome and opened no windows until it was stopped and started again. It
    is Waydroid's bug; USING.md tells the user to click Stop.
  - Android's own title bar instead of KiteOS's frame.
  - Not tried: a real computer's GPU path, With Google Play's Play Store after registering, touch.
  - Seen in the test VM, not caused by kite-android: `/usr` and `/etc` are `drwxrwxr-x` (group-writable,
    `/usr` dated 2026-12-07, before this work). Check whether the vmtest build (or the release ISO) makes them
    so; Debian has 755.

### ARM translation (2026-12-09, KiteOS 2.1.19, kite-android 1.1.0)

Apps made only for phones' ARM processors, through a native bridge in Android. Audit, decisions and design in
[android/ARM.md](android/ARM.md); user side in [android/USING.md](android/USING.md); release note
[release-notes/2.1.19.md](release-notes/2.1.19.md).

- **Decisions (owner):** by processor (libndk_translation on AMD, libhoudini on Intel); downloaded on switch-on,
  never shipped (asked to pack them first; withdrawn after the licence fact check: libndk's licence allows
  redistribution only with the sale of an AMD processor, libhoudini has none); binfmt_misc left out; a switch in
  the manager, off by default, plus `androidctl arm on|off|file`.
- **Code:** `kiteandroid/arm.py` (pins, per-file lists, extraction checked file by file, removal), helper
  `arm-on` / `arm-file` (stdin, the agent opens the person's file) / `arm-off`, agent `SetArm` and
  `ArmFromFile` and an `arm` block in `Status`, the manager's "Apps made for phones" section.
  Pins: `/usr/share/kite/android/arm.conf` and `arm/{libndk,libhoudini}.sha256` (170 and 643 files).
- **Tried in the VMware VM (Intel, so libhoudini), from the released 2.1.18 plus kite-android 1.1.0:**
  - Switching on: 18 s (75 MB from the first mirror), 643 files and 208 MB in `/var/lib/waydroid/overlay/system`.
    Waydroid's own `[properties]` are enough: Android reports `ro.dalvik.vm.native.bridge=libhoudini.so` and the
    ARM ABIs, and both zygotes start with `-XX:NativeBridge=libhoudini.so`. The community script's `resetprop`
    (a Magisk binary) is not needed.
  - Two ARM-only F-Droid apps (picked from F-Droid's index, checked by its SHA-256): UDP Bus
    (`libudphub.so`) and RetroDrawing (libGDX) install with `primaryCpuAbi=arm64-v8a`; RetroDrawing opens in
    its own window and draws, with `libhoudini.so` mapped in its process. Before switching on, the same apps
    were refused.
  - KiteOS's binfmt_misc table stays as it was (`python3.13` only).
  - Off: every file, empty folder, property and the state file go; the apps and their data stay.
    "Use an archive file" (the zip given on stdin): 4 s. A zip with one byte changed in `lib64/libhoudini.so`
    is refused ("not the file KiteOS checked") and nothing is installed. libndk: downloaded and all 170 files
    checked, then removed again; **Android was not started with it**, because its licence allows running it
    only on AMD processors and the VM is Intel. Nothing is left in the download cache.
  - The switch and both confirmations in the manager window.
- **Found and fixed on the way (also in 2.1.18):** upgrading kite-android while Android is paused left a
  frozen container that nothing could stop (`postinst` stopped Waydroid's container service before restarting
  the agents; a frozen container cannot be stopped), and every later start failed with "Container is already
  running". `postinst` now restarts the agents first (they thaw and stop Android); tried again in the VM with
  Android paused: container stopped, the next open worked. A test holds the order.
- **Seen once, not from ARM translation:** Android's System UI crashed at the first start (KeyguardService,
  before ARM was on) and Launcher3 crashed once inflating its recents view (Java); apps kept working.
- **Not tried:** libndk running on a real AMD computer; a real Intel laptop; heavy games; the cost on battery
  (only a real laptop can tell; nothing runs for it while no ARM app is open). Not proven: that the mirror's
  files are Google's and Intel's unaltered builds (ARM.md says how that could be checked).
- **Tooling:** `tests/vmware/kitevmw.ps1 put` (Windows OpenSSH `scp`) failed with exit 1 this time while `ssh`
  worked; Git Bash's own `scp` with the same key worked. Not looked into.

### Shared folders: every home folder (2026-12-09, KiteOS 2.1.19)

Owner: list every folder of the home folder with a switch; Downloads, Pictures, Documents and Music shared by
default (Videos no longer). `kiteandroid/shares.py` `folders()`: the five usual folders first (XDG user-dirs, as
before), then every other visible, real (not a link) folder directly in the home folder, A to Z, key
`home/<name>`, off by default. Another folder goes to a top-level Android folder of its own name; a name that
matches one of Android's own folders (Android, DCIM, Movies, ...; Android's storage ignores capitals) gets
" (KiteOS)" so Android's own folders are never covered. `androidctl shares` lists them; `androidctl share`
takes a key, a folder name or a path. Settings key stays `shares` in `~/.config/kite/android.json`; on a
computer where Videos was never switched by hand it is now off (said in the release note).
Tried in the VM: the list, defaults, ~/Projects and ~/DCIM switched on (Android shows `Projects` and
`DCIM (KiteOS)`, its own DCIM untouched), a file saved from Android lands in ~/Projects as the person's own,
switching off while Android runs unmounts at once, the switch in the window. Not done: a folder made while the
window is open appears at its next refresh (no folder watcher, for the battery).

### Phone window keys for videos (2026-12-10, KiteOS 2.1.19, kite-phone 1.2.5, plug-ins 0.5.19)

Owner: with a video in a phone app's window, Up/Down swipe 40 % of the window's height from the centre (Down:
the finger goes up), Space plays and pauses, Left/Right rewind and go forward; Ctrl+Up/Down one wheel step in
every phone window; everywhere else, and while a text field has the focus, the keys are the app's. The rules
are in `kite-phone-keymap.hpp` (meson test `phone-keymap`), the swipe numbers in `kite-phone-swipe.hpp`;
kite-phone-windows carries the same rules in `Core/PhoneKeymap.cs`. Companion 1.0.29 says on the events stream
which apps shown here are typed in, have a media player (its media sessions, needs notification access) or
show a video view covering half the window; kite-phone writes it to `$XDG_RUNTIME_DIR/kite/phone-apps/<phone>`
("typing|player|video <package>" lines), which the plug-in reads per key press. No file (older companion, the
mirror, the stream gone): only Ctrl+Up/Down are taken. Space in a video app with no player taps the middle.
Battery: the companion looks at the windows only while the computer streams apps, 150 ms after things settle;
players through Android's callbacks. Tested: meson 10/10 and the phone shell tests in the rig. Not yet on a
real phone: whether apps honour rewind/fast-forward, and how well the video-view check finds TikTok-style
players. Found on his phone (2026-12-10, YouTube Shorts): the companion looked 150 ms after a tap, before the
Short's SurfaceView existed (it covers 81 % of the window once playing), and a playing video sends no event;
companion 1.0.30 looks again at 1 s and 3 s. YouTube's media session stays STOPPED in Shorts, so only the
video-view check catches them.

### Phone window keys: detection removed (2026-12-10, KiteOS 2.1.22, kite-phone 1.2.8, plug-ins 0.5.21)

Owner, after the video/typing/pager detection kept missing in X and Shorts: "remove all detection ... just let
the keyboard works as it is". Every key now reaches the app; only Ctrl+Up/Down (one wheel step) is taken
(`kite-phone-keymap.hpp`). Gone: the swipe (`kite-phone-swipe.hpp`), Space's tap and media keys, the phone-apps
file kite-phone wrote, and on the phone companion 1.0.35's ShownApps/Players/FOCUS/DUMP and its Up/Down key
filter (its accessibility service reads no window content again). The touchpad finger was removed the same day
(owner: "just use them as normal for scrolling"; `kite-phone-drag.hpp` and its test gone), after the Windows
port's 1:1 version, which read the touchpad's contacts in millimetres, still did not feel right. Companion 1.0.36
puts the media volume at full while the computer streams windows and back after:
Android applies the phone's volume before scrcpy captures the sound, so the phone's volume turned the computer's
sound down too. kite-phone-windows 1.0.9 does the same. Not yet compiled here: the plug-in needs
build-compositor.yml (no compiler on the Windows laptop); phone shell tests pass in the rig apart from the six
that need GLib.

Media volume slider (owner: "controll device volume in the kite-phone", the phone's media volume; Windows and
KiteOS 1:1). Companion 1.0.37 adds MEDIA (`--ei level`) and the volume in hello (`media`, `mediaMax`) and in
`media` events (from Android's VOLUME_CHANGED_ACTION, said only when the shown level changes). While windows
stream the companion turns the volume up to full. 1.0.38
always releases a hold on streaming=false (a restart mid-stream had left one) and logs
the broadcasts (tag KiteEvents). 1.0.39 (pinned, MIN_VERSION 39; logs gone) reports and sets the real level,
held at full too (owner: "companion app max the volume to 100%, but kite-phone dont see that"); 1.0.37 had
shown and set the level to go back to. The agent keeps `volume_known` like `ringer_known`; GetPhoneStatus has `volume`
and `volume_max`; D-Bus SetVolume(phone, level as a string); `phonectl volume [PHONE] LEVEL`. The Phone app's
slider sends 150 ms after it rests, only for a move by hand (GtkRange change-value; on Windows the slider once
sent 0 by itself as the window opened). Testing: `cmd media_session volume --set` does nothing on the SH-M33;
use `cmd audio set-volume 3 N`. Battery: no new process or timer; one broadcast per volume change on the phone.

### Two-finger touchpad scrolling as a finger (2026-12-10, plug-ins 0.5.20, not released)

Owner: two-finger scrolling in a phone window, any direction, as touching the screen; audit first, then
"go ahead". `kite-phone-drag.hpp` (meson test `phone-drag`) holds the rules, `kite-phone-keys` drives its
virtual pointer: only finger-source axis events from a real device, no modifier, over the active phone
window's picture (decoration margins left out). The finger touches only after 24 px of scrolling (never a
tap), starts at the pointer kept out of the window's outer quarters, follows 1:1 in layout pixels, is lifted
12 px from an edge (a new touch after 24 px more), on the axis stop and after 150 ms at rest (never a long
press); the pointer goes back where it was. Wayfire 0.9 supports IGNORE only for button, key and touch-down
events, so taken axis events go on with delta 0 (the client sees an axis stop). Any other pointer motion or
click lifts the finger first. Mouse wheels are untouched. Not tried on a real touchpad yet: the 1:1 scale
(Wayfire's touchpad scroll speed may apply after the signal), how Android flings at the edge lift.

## On-screen keyboard: the taskbar button, the lock and login screens (2026-12-10, kite-shell 2.1.20)

Owner's requests, one after another, each tried on the Fujitsu (test debs 2.1.20~test1..4):
- **The taskbar's keyboard button** (kiteshell/panel.py, the old Hide chevron's place at the far left): shown while
  kite-osk runs (the Keyboard tile, tablet mode, no keyboard on a touch screen: osk.available() tells the panel),
  `input-keyboard-symbolic`, shaded (`.keyboard-up`) while the board is up. Click: osk.toggle_keyboard() ->
  Runner.ask_toggle() -> SIGUSR2 -> oskview Keyboard.toggle().
- **No opening or closing by focus** ("since text area focus a bit problematic, dont automate open and close"):
  activate() only remembers the field's kind (its page) and deactivate() does nothing; the field-to-field hide
  debounce timer is gone. Then "type on physical keyboard will automatically close the osk": a key seen through
  the input method's keyboard grab hides it again (client.on_physical_key = keyboard.hide_key).
- **Typing with no text field** (apps without Wayland text input): oskwl.CharKeys gives each character its own
  key in the virtual keyboard's keymap (evdev codes 130..247, keysym "U%04X", least recently used reused, the
  keymap re-sent only for a new character), as wtype does; commit_text() falls back to it when there is no
  input-method context.
- **Taller keys** ("a bit taller"): 10.5 mm on a laptop/tablet screen (was 9), 8 mm on a phone (was 7.5); size
  unknown: a sixteenth of the height up to 66 px (was an eighteenth, 60). The Fujitsu: 53 px keys, 245 px board.
- **Lock and login screens** ("so I can type my password"): the layer-shell keyboard cannot show over a session
  lock or in cage, so kitelock/keyboard.py draws the same oskview.Board inside the screen (kitelock/ui.py
  Screen.add_keyboard), typing into the sign-in box through EntrySend (insert-at-cursor, backspace, activate).
  At the very bottom, the corner buttons moved up just above it; no preview strip there (headroom 0: it would
  cover the corner buttons). A Keyboard corner button; a physical key hides it (Screen.hide_on_typing).
  Automatic by device mode (Mode/wanted()): a touch screen and the SW_TABLET_MODE switch on (or no keyboard);
  the lock screen also honours the Keyboard tile and Automatic off. The login screen reads the switch through
  the existing uaccess rule (71-kite-input.rules), which logind applies to the greeter's _greetd session.
  Limit: the Fujitsu's "Intel HID switches" appears only at the first detach after boot.
- **Two bugs found on the way:** (1) panel.py used `self.keyboard` both for the OSK's oskmodel.Line and for
  Super+T's True/False, so the new button crashed the osk and tablet parts at shell start ("left out
  (AttributeError: 'bool' object has no attribute 'state')"); the Line is now `self.osk_line`. (2) Showing the
  board straight from the SIGUSR2 callback blocked kite-osk for good in `win.show_all()` (main thread on a
  futex; found with faulthandler on SIGWINCH); both signals now go through later() (an idle call), as a
  focused field always did. A stuck kite-osk also keeps the input method bound, and Wayfire refuses a second
  ("Trying to bind to input-method-v1 while another input method is active"), so every new kite-osk was cut off.
- **Key sound** ("Play sound when clicking on osk", then "a little" lower, then 50 %): kiteshell/oskclick.py, a
  soft tap (osk-key.wav from artwork/render-sounds.py tap(), level 0.11) as a finger goes down, on the desktop
  board and the lock/login boards; Settings > Keyboard > Key sounds (`osk_sound`, missing: on). Findings, all
  measured by recording the default sink's monitor with parec and counting bursts: a kept GStreamer pulsesink
  player lost every tap after the first (EOS then pause cut it; rewinding never replayed), a fresh pulsesink
  stream lost its first tap while the smart filters linked; `pw-play` per tap is reliable because a pw_stream
  pulls only once linked. The sound card sleeps after 1 s (snd_hda_intel power_save 1, TLP) and waking eats a
  30 ms tap, so a silent `pw-cat` from /dev/zero keeps the path awake from the board opening until 10 s after
  the last key (a key with the path asleep plays WAKE_MS 250 later). A "no sound" during testing turned out to
  be Settings > Troubleshoot > Restart sound leaving the card with no profiles (Dummy Output only); a second
  restart of pipewire + wireplumber brought it back. Not investigated further.
- **Several fingers at once** left keys down: Board.seq_id numbered touch sequences by their place in a list,
  so lifting one renumbered the others; each now keeps its number until it lifts, and the last lift drops any
  stray touch press.
- **Lock screen media card** (what is playing) sat under the keys: it moves up by the keys' height
  (MEDIA_LIFT + keys) and the sign-in makes room above it.
- **Closing in reverse** ("on osk close, move the window first then close osk"): hide() announces CLOSING at
  once with the slide's start CLOSE_WAIT_MS (160) ahead, so the taskbar gives the windows their room back and
  holds its lift (oskmodel.lift_at before t0) while they re-lay out under the board; then the board and the
  taskbar slide down. A show() during the wait cancels it. Reduce motion closes at once.
Battery: nothing new runs while idle; the lock and login screens add one fd watch on the switch.

## The screen turns with an animation; the camera stays upright (2026-12-10, plug-ins 0.5.22, kite-shell 2.1.20)

- **kite-rotate** (owner: "smooth animation", turn and fade): kiteshell/tablet.py's Screen.rotate asks
  `kite-rotate/prepare {"output"}` over IPC (unless Reduce motion), waits TURN_WAIT_MS (60), then sets the
  transform. The plug-in copies the next frame (post hook, glBlitFramebuffer into its own framebuffer_t),
  and on output_configuration_changed_signal with OUTPUT_TRANSFORM_CHANGE draws for `duration` (350 ms) the
  copy turning by kite-turn.hpp's degrees() and fading out while the live frame turns in from -deg, both
  with render_transformed_texture in a centred ortho projection; set_redraw_always only during the turn; a
  prepare with no turn is forgotten after 1.5 s. Tried on the Fujitsu: smooth, the defaults (direction 1,
  invert_y false) right. Only the automatic rotation animates (Settings > Display does not ask yet).
  **Lesson:** adding a NEW plug-in to a running session (kite-shell-config build after installing it)
  crashed Wayfire and the whole session: Wayfire reads plug-ins' metadata only at start, and an
  option_wrapper_t for an unknown option throws. kite-rotate reads its options with
  config.get_option<T>() and a default (kite-drag-raise already did). A new plug-in is tried after a
  sign-out/in, not loaded live. Built with build-compositor.yml on a pushed wip/rotate-turn branch.
- **Camera upright** (owner: "the camera not rotate correctly"): kite-camera turns the preview (the
  view-flip / sink rotate-method), photos (GdkPixbuf.rotate_simple) and new recordings (rec-flip) by
  cameradata.image_turn(screen quarter from `wlr-randr --json`, facing); re-read when a GdkMonitor's
  geometry changes. Facing: the firmware's USB physical_location says "unknown" on the Fujitsu, so the
  sharpest of two or more cameras faces away (FJ 5M Camera), the others face the person; FRONT_SIGN 1,
  BACK_SIGN -1, checked on both cameras. Then "why the back camera mirror?": the mirror settings apply to
  a front-facing camera only (CameraWindow.mirrors), their menu words say so.

## KiteOS Phone: a finger scrolls, it does not tap (2026-12-10, kite-phone 1.2.10, kite-shell 2.1.20)

Owner: "scrolling with touchscreen clicked the item in all tab ... learn from start menu". Found with an
instrumented copy of the app (a Gdk.event_handler_set logger, app id org.kiteos.PhoneDebug, opening off):
- **Apps:** a finger on a tile (an EventBox with its own window, no touch mask) became a pretend mouse
  press with NO motion between press and lift: the scrolled window saw no slide, did not scroll, and the
  lift opened the app. Start's tiles get GDK_TOUCH_MASK from their drag source's gesture, so the finger
  stays a touch and the scrolled window takes the slide. The tiles now add TOUCH_MASK and
  BUTTON_MOTION_MASK. **Lesson:** a child with its own window inside a kinetic scrolled window must ask
  for touch, or slides become taps. My first try (kitetouch.hold_gate on every tab) did not help: the
  press it waited for never came with any movement.
- **Photos:** KiteOS Files' rule (owner): kitetouch.hold_gate, tap selects, tap on a selected photo
  opens, a held selected photo flashes (pages.TileFlash, a GrabFlash painted over the FlowBoxChild after
  the list draws) and drags past drag_px(); kinetic scrolling is held off while held.
- **Files:** no hover from a finger (pages.no_touch_hover: touch enter/motion stopped after the drag
  source's handlers). **Manage** was already right.
- **kitetouch._heal** also sends a LEAVE (mode TOUCH_END) to the window of a cancelled touch: the tab
  pills stayed lit after a held touch the compositor took back (every KiteOS app).
Tried on the Fujitsu with 1.2.10~test2 / 2.1.20~test11. Battery: nothing new runs; the flash only while
an item is held.

## Taskbar: hide only for a maximised window (2026-12-10, kite-shell 2.1.21)

Owner: "I want the taskbar hide intelligently rather than always"; planned with the mac layout in
[notes/taskbar-hide-and-mac-layout.md](notes/taskbar-hide-and-mac-layout.md) (Part 1 is this; Part 2, the mac
layout, is not started). Decisions there: only maximised or full-screen windows count, a fourth mode beside
`overlap`, Never stays the default, a bottom swipe shows a hidden bar first.
- **Only the focused window counts** (owner, after the first test build: "when window is maximize meaning
  the focus window ... when switch focus to maximize one, then it close again", then "same apply for window
  over"): `autohide.focused()` (the `activated` toplevel) decides for `overlap` and `maximized` alike;
  focus a window that does not cover the bar (or none) and it comes up, focus one that does and it goes.
  `view-focused` joined `COVER_EVENTS`.
- **`taskbar_autohide = maximized`** (kiteshell/autohide.py `fills()`, `zone()`): the bar hides while the
  focused window is full screen or maximised (`tiled-edges` 15 in window-rules/list-views, checked on the
  Chromebook). Its 40 px exclusive zone is kept, as with auto-hide off, while no mapped, unminimised app
  window on its screen's desktop is maximised or full screen; with one (focused or not) the zone goes and
  stays gone while the focus moves, so maximised windows never resize at a change of focus (a smaller
  window focused beside them has the bar over its foot). It comes back over the window for the pointer,
  the holds or a finger. panel.py reads it with the same window events as `overlap` (`COVER_EVENTS`,
  100 ms after they settle); the keyboard lift is dropped when a window takes a lifted bar's place.
- **autohide.room()** now follows the bar's zone (`note_zone()`): pop-ups leave the bar's height free only
  while the bar has no zone, so they do not sit 80 px up in the new mode.
- **Touch** (every hiding mode): kiteshell/gestures.py asks `autohide.reveal_by_touch()` first at a bottom
  edge swipe; a hidden bar comes up with a "touch" hold that ends 3 s (`TOUCH_MS`) after the last press on
  the bar. With the bar up the swipe opens Task view as before.
- **Settings > Appearance:** the switch is a drop-down, "Hide the taskbar": Never / Always / When a window
  covers it / When a window is maximised (`looks.AUTOHIDE`; old values read through autohide.parse_mode).
Battery: nothing new runs while idle; the window events are the ones `overlap` already used plus a focus
change (one IPC read 100 ms after it), and the touch hold is one timer only after a touch reveal.

## Frosted taskbar and Start, Mica in KiteOS apps (2026-12-11/12, released in 2.1.31: kite-shell 2.1.24, kite-phone 1.3.2, plug-ins 0.5.25)

Owner: "try frosted blur on the taskbar", then "the tint should be light or dark (depend on the light mode)",
then "do the same for start menu".
- **Blur:** Wayfire's stock `blur` plug-in (in the `wayfire` package, nothing new to install) in the base
  plug-in list, `[blur] blur_by_default = app_id is "kite-panel" | app_id is "kite-start"`: a layer-shell
  namespace is the surface's app-id in the compositor (window-rules/list-views: the taskbar is type `panel`,
  role `desktop-environment`, 1536 x 40 on the Chromebook), so windows and the pop-ups are not blurred.
  `toggle = none`.
- **Start's full-screen surface is fine:** Start's window covers the screen (it catches a click outside the
  drawer), but Wayfire 0.9's blur shows only where the surface itself shows; tried on the device, the screen
  round the drawer stayed sharp and the drawer's soft shadow left no haze.
- **Start** (start.css): the drawer is `@start_glass` (`alpha(@theme_bg_color, 0.85)`; 80 % was tried and put
  back; the shell's dark theme_bg_color makes it dark by itself), with the same glass
  edge as the bar all round: `border: 1px solid @start_glass_edge` and `inset 0 1px @start_glass_shine`
  before its shadows (dark values in shell-dark.css). The menus stay solid.
- **Start's open folder is frosted too, its backdrop clear** (owner: "do the same for folder, make backdrop
  transparent"): `.dim` (the layer over the drawer that catches the closing click) is transparent; the card
  is `@start_folder_glass` with the glass edge, over the drawer's apps blurred by `frosted_backdrop()`
  (start.py `draw_folder_backdrop`). Then "the blur should more spread and give the tint not just plain
  white, but from white + tint like taskbar, also make the folder more rounded": FOLDER_BLUR = (1/20,
  three 3 x 3 passes, 40 px round it) against the pill's (1/12, two, 24 px); the tint is
  `alpha(mix(@theme_base_color, @theme_bg_color, 0.5), 0.55)`, half white, half the taskbar's colour (which
  follows the wallpaper's accent); corners 24 px (FOLDER_RADIUS; 8, then 16, then 24). About 0.6 ms a redraw off screen.
- **Folders open and close with an animation; the drawer behind stays clear** (owner: "give some animation
  when open/close folder"): the revealer has no transition now: `fold_animate()` takes `flevel` 0 -> 1 in
  FOLDER_OPEN_MS 180 (ease out) and back in FOLDER_CLOSE_MS 140; the card's opacity follows it, and the
  card is drawn from FOLDER_ZOOM 0.92 to full size round its middle (the scale is set on the cairo context in
  its draw handler, before GTK draws it). Reduce motion: fade only. `close_folder()` runs the close animation
  first, then closes; Start's own close, typing and search still close a folder at once. A frame tick only
  while it moves. Tried and dropped the same day: blurring the drawer behind the folder (the folder's blur,
  then a lighter one, then the folder's again with the sharp list faded out so the drawer's glass showed);
  owner: "ok no backdrop blur". The `.dim` layer is clear and only catches the closing click.
- **Quick settings, the calendar and notifications are frosted too** (owner: "apply frosted and tint to quick
  setting, calendar and notification"): `kite-popup` and `kite-notify` joined the blur rule (kite-popup is
  also the bar's overflow lists, which come along). shell.css: `.kite-popup-card` and `.kite-subcard` (the
  calendar's two cards) are `@shell_glass` (`alpha(@shell_surface, 0.85)`) with `@shell_glass_edge` all round
  and `inset 0 1px @shell_glass_shine` before their shadows; notify.css: the cards are `@notify_glass` (their
  old mix of bg and base at 85 %) with the same edge. Edge colours as the bar's, dark ones in shell-dark.css;
  notify.css names them again (it is a sheet of its own). Tiles and rows inside keep their own fills.
- **KiteOS Phone's column shows the wallpaper, frosted (Mica)** (owner: "I need that kind of blur for kite-phone
  sidebar", then "for kite-phone use the blur from wallpaper one"; asked first for Start and the pop-ups, then
  "I'm good with current for taskbar + popup": they keep the compositor's live blur). New kite-shell module
  `kiteshell/mica.py`: the picture the screen shows (kiteshell.wallpaper's per-screen picture and fit; a
  slideshow's current picture is the shell's own, so Mica shows desktop.json's) drawn 120 rows high, blurred
  with the lock screen's Gaussian (kitelock.wallpaper.blur, sigma 3 % of the height) and saturation 1.2, in a
  thread (about 0.3 s on the Chromebook, once), kept in memory and ~/.cache/kite/mica-<key>-<W>x<H>.png.
  `mica.Follow(window, changed)` asks Wayfire where the window is (window-rules/list-views: this pid and title;
  its `geometry`, the window without its shadow, plus a widget's place from the window's title bar, from the
  corner of the desktop under the window's middle (not modulo: a window dragged off the left edge, x -117, had
  wrapped to the wallpaper's right side); never the view's `bbox`, which moved to (424, 74) and (23, 441) while a window at (173, 74) opened) and listens to window events only while the window is mapped. kite-phone:
  `.kite-phone-side` paints `mica.paint()` in its draw handler, then its old colour at 90 % over it ("use 90% tint"). "there is a gap at the top of sidebar": the
  notice area's two empty boxes kept their 6 px spacing above the pages; they now hide while empty.
  Then "try to give title bar/top element the same": the header bar (class `kite-mica`) has its background
  cleared by a provider at GTK's user priority + 5 (above kite-chrome-dark.css at + 1) and `draw_header` paints
  the frosted wallpaper, then `kite_dark_page` (dark and mixed mode, kitetheme.chrome_dark) or `kite_page` at
  90 % (100 % until the picture is there), inside 8 px top corners (square when maximised, tiled or full screen).
  Then "when window is not focus use the old styling" (as Windows 11's Mica): both are frosted only while the
  window is active (`frosted_now`); `notify::is-active` repaints them and starts or stops `Follow`, so a Phone
  window in the background wakes for no window events. In the background the column's 90 % tint lies on the
  window's own colour and the title bar is its solid colour: the look from before.
  Then "why it not continious while dragging?": Wayfire 0.9's move plug-in never moves a dragged window
  (the shared core_drag_t draws it at the pointer through a scale_around_grab_t transformer and moves it in
  adjust_view_on_output at the drop), so no window event comes until then. kite-place (plug-ins 0.5.25,
  built with nlohmann-json like kite-scale-titles) offers `kite-place/drag-watch`: per motion
  {view-drag, view-id, output, x, y, width, height}, the window proper as drawn (transformer box plus the
  window's shadow offset, output-local), and view-drag-done at the drop; nothing is sent without a watcher.
  `mica.Follow` watches it while started and uses the reported corner during a drag. Tried on the Chromebook
  (test build of plug-ins 0.5.25 from branch test/frosted-drag, run 48845334687, meson tests 11/11): 16 drags
  of the Phone window sent 3,156 reports, about one per pointer motion.
  Then "while drag the color is old color, not mica": the compositor's drag takes the window's focus, so
  the not-focused rule turned the frost off and stopped Follow, drag reports included. Now an inactive window
  only `pause()`s (the general events; the drag reports stay, they come only during drags) and
  `frosted_now()` is true while its own window is dragged (`Follow.dragging()`).
- **Every KiteOS app** (owner: "now apply the same to all kite apps"): the Mica code moved from kite-phone into
  kiteui (`Window._mica_setup`, `_draw_header`, `mica_now`; `kiteui.mica_side(widget)` for a column), so every
  kiteui.Window's title bar is frosted (the tab row's colour, `kite_tabbar`, in a tabbed window). Columns that opt
  in, each with its colour at 90 % in its CSS: Files `.kite-files-side` (kf_surface), Settings
  `.kite-settings-side`, Task Manager `.kite-tasks-rail`, Music `.kite-music-side`, Phone `.kite-phone-side`, and
  Camera's shutter bar `.kite-camera-bar` ("in camera give this bar mica as well"). Follow picks, among a
  process's windows with one title (kite-apphost holds Files and Settings), the one it was, else the focused one.
  Each open app window keeps one IPC connection for drag reports; every drag's motions reach every such window
  (a Python wake each), only while something is dragged. core_drag_t's
  all_views is private in 0.9, hence the main view's transformer through get_transformer<>(). Checked
  live with a test window (the right part of the wallpaper under it); tests/shell/test_mica.py. Release:
  kite-phone's Depends must ask for the kite-shell that has mica.py; a hand-copied mica.py is not removed by
  `apt-get install --reinstall kite-shell` (delete it when putting back).
- **Glass edge** (owner: "a thin top border like glass edge"): `border-top: 1px solid @shell_bar_edge` (black 8 % light,
  white 14 % dark) with `box-shadow: inset 0 1px @shell_bar_shine` (white 70 % light, 5 % dark) under it;
  shell-dark.css only names the colours (its old `border-top-color` rule is gone).
- **Tint:** `shell_bar` is `alpha(@theme_bg_color, 0.85)` in shell.css and `alpha(@kite_dark_page, 0.85)` in
  shell-dark.css, so the mode decides light or dark with no code. The bar window itself stays transparent.
- **Tuned by eye on the Chromebook** (owner, about a dozen rounds): kawase offset 4.0, 3 passes, degrade 3,
  saturation 1.2; tint 85 % in both modes (tried 70-90 %, offsets 2-4, 1-4 passes). Blur values can be tried
  live per account (`kite-shell-config set blur kawase_offset 3.0`, picked up at once); the tint needs the
  stylesheet copied in and `kite-desktop-restart`.
- **Checked on the device:** a window of sharp red/black stripes moved under the bar (configure-view over
  IPC) came out as a smooth wash in light and dark mode; Start opened over a window came out frosted in both
  modes. tests/shell/test_frosted_taskbar.py holds the rule, the strength, the tints and the edges.
- **Battery: not measured.** With the bar's exclusive zone (Hide the taskbar: Never) only the still
  wallpaper is behind it; the blur is worked out again only when the bar or what is under it is redrawn (the
  clock once a minute, a hover, a window sliding under a hiding bar). Start costs blur work only while it is
  open, mostly as it slides in. Nothing new runs while idle. Open:
  whether Battery saver should switch it off (the shell would then need an opaque bar again).

## Quick settings Bluetooth list (2026-12-12, released in 2.1.32: kite-shell 2.1.25)

Owner, after his Galaxy Buds Pro would not show up (they were not in pairing mode): "in quick setting while
scannig only shows bluetooth with name, also dont automatically scanning on bluetooth page, give separation
between paired device and new device". Asked which page: Quick settings only; Settings > Bluetooth unchanged.
- **Named devices only** (`quick.bluetooth_devices`): a device nearby whose Alias is its address (BlueZ gives
  it with dashes, `FE-67-E3-6D-CE-EC`) is left out; a paired one stays. The old `named` test compared the
  Alias with the colon address and never matched.
- **Two groups** (`bluetooth_groups`, `Page.show_grouped`, `.chooser-section` in shell.css): "Your devices"
  (paired, connected first; heading hidden when none) and "Devices nearby" (always shown while on).
- **Search on Refresh only:** `BluetoothPage.entered` and switching on no longer call `search()`; the line
  under "Devices nearby" (`bluetooth_hint`) says "Looking for devices…" during a search, else "Press Refresh
  to look for new devices." `searching()` refreshes the page so the line follows the search.
- **Tests:** tests/shell/test_panel_data.py (`test_bluetooth_devices`, `test_bluetooth_groups_and_hint`).
  Checked on the Fujitsu with a stand-in runner (no pytest there) and screenshots of the page drawn from the
  repo with sample devices; not tried live before the release (no sudo in the session).
- **Battery:** less than before: no discovery unless Refresh is pressed.

## Phone picture quality and the laptop's own Wi-Fi (2026-12-12, released in 2.1.33: kite-phone 1.3.4, plug-ins 0.5.26)

Owner: "in the title bar of an app stream I can reduce the quality by percent manually". His answers: the
percentage is **resolution** ("agent can request smaller resolution and scale in the laptop"), for **that window
only**, **80 % by default** at every open, a **new button with a menu of steps**.
- **Button** (kite-decor `button_t::QUALITY`, a gauge, left of the keys button, app windows only like the fit
  switch): runs `phonectl quality APP-ID` → agent `QualityMenu` → SIGUSR2 to the own window → `quality_menu`
  (Gtk.Menu, steps `sessions.QUALITY_STEPS` 100…50, the window's own ticked). A step chosen is printed as
  `QUALITY: N`; the agent (`session_line`) reopens the window at N like the fit switch (`s.reopen`), and
  `start_session(quality=)` carries it over the reopen (the fit switch's too). A new open starts at the default.
  scrcpy windows get a message (they draw at the screen's pixels).
- **How fewer pixels:** the step is the own window's draw scale (`own_draw_scale(scale, quality)`, replacing the
  fixed `OWN_DRAW_SHARE` 0.8): the phone display is made at scale × N % pixels a point and a lower dpi, so the
  layout in dp stays; `KITE_PHONE_DRAW` and `KITE_PHONE_QUALITY` go to the window. `MIN_DRAW` 0.5 (80 dpi);
  `display_size`/`follow_display` now accept scales under one. **Default** (`default_quality`): 80, or the next
  step that keeps one pixel a point, so a 1x screen (the Chromebook) stays at 100 = as before; 1.25x = 80 = 1.0
  as before.
- **Checked on the Fujitsu** (Infinix over Wi-Fi): X at 60 % reopened from his pick in the gauge's menu, phone
  display 312 × 584 / 120 dpi (80 %: 408 × 776 / 160); Files by Google captured from the phone at 80 % and 60 %
  had the same layout. Not tried: resizing a window at 60 % (relies on scrcpy keeping the display's dpi on a
  flex resize). Phone Settings on the Infinix is oversized on any virtual display (it sizes from the main screen).
- **The laptop's own Wi-Fi** (from the "App stream resolution" session's findings; owner chose the values): the
  Fujitsu's AX201 has channel 36 disabled (regdom 00), so it sits on Residence3 2.4 GHz while the phone is on
  5 GHz at 259 Mbit/s; a 6 Mbit/s stream queued on the laptop's leg (pings 8–437 ms while streaming).
  `sessions.host_wifi` reads the default route's interface (`/proc/net/route`) and, only if it is wireless,
  `iw dev IF link` (freq, tx bitrate; iw comes with kite-shell), in `measure_link` (before a window, once a
  minute while streaming: no new timer). `bit_rate`/`stream_profile` take `slower_link` (phone's or laptop's) and
  cap at `HOST_24GHZ_MOST_MBPS` 3 while the laptop is on 2.4 GHz; under 20 Mbit/s the laptop link is poor (20 fps,
  64K audio). A gateway ping was left out (the pings to the phone already cross the laptop's leg); no hint text
  (his choice). Checked: X at 3M / 30 fps, the laptop received 3.2 Mbit/s over 10 s (6.6 before).
- **Tests:** tests/shell/test_phone_core.py, test_phone_agent.py (258 phone tests with a stand-in runner, no
  pytest on the Fujitsu); plug-ins compiled and their meson tests passed in run 48862911937.
- **Battery:** lower quality steps send fewer pixels (less encoding on the phone, less Wi-Fi); the 3 Mbit/s cap
  halves the radio's work on 2.4 GHz. One extra `iw` call per link measurement; nothing new runs while idle.

## Quick settings Open Phone (2026-12-12, released in 2.1.34: kite-shell 2.1.26)

Owner, with a screenshot: "cannot open kite-phone from this button". The Phone page's "Open Phone" ran a bare
`kite-phone`, which is not on PATH (the package puts the app in `/usr/lib/kite/phone/kite-phone` and only
`phonectl` in `/usr/bin`); `run()` printed the error to shell.log and nothing showed.
- **Fix (b13dc48):** `Page` takes `settings_app` (a .desktop id) next to `settings_argv`; the Phone page passes
  `org.kiteos.Phone.desktop` and the card's new `launch_app()` starts it with `Gio.DesktopAppInfo`, as Start
  does. The other pages are unchanged.
- **Checked** live on the Fujitsu: the file installed by hand with his sudo, `kite-desktop-restart`, button
  clicked by the owner. No unit test (pytest is not on the Fujitsu).
- **Battery:** no change.

## Power button: two presses, a hold, lock and screen off (2026-12-12, branch wip/power-button-press: kite-shell 2.1.27, plug-ins 0.5.27)

Owner: "configure long press in kite-settings, also add lock screen (screen lock + screen off)", and "when
screen locked and off, a press of the power button turns the screen on".
- **The Fujitsu cannot report a hold.** A read-only evdev watch (sudo) saw the button only on "Intel HID 5
  button array" with down and up at the same instant, 0 ms on a ~2 s hold: intel-hid reports the press with
  autorelease and drops the firmware's release; ACPI's Power Button does the same. The ACPI interrupt
  counters (`/sys/firmware/acpi/interrupts`) showed nothing either. Owner's choice: two presses on every
  computer, and a hold only where the button reports one (a patched intel-hid via DKMS was offered and not
  taken).
- **Settings > Battery > Power button and lid:** "When I press the power button", "When I press it twice"
  (within 400 ms) and "When I hold it" (1.5 s, before 4 s firmware cut-offs). The last two are shown, and
  acted on, only once the shell has seen the button can: two presses arriving within 400 ms
  (`POWER_TWICE_SEEN=yes` in buttons.conf), a press of 25 ms or more (`POWER_HOLD_SEEN=yes`). A single press
  waits 400 ms for a second one only where two presses have been seen and "twice" does something. One list for all three: Ask me, Sleep, Hibernate, Shut down,
  **Lock and switch the screen off**, Do nothing. Two presses and a hold default to Do nothing, so nothing
  changes for anyone who does not choose.
- **Lock screen (owner's answers):** locked and off: a press only switches the screen on; locked and on:
  "Ask me" and "Lock" switch it off (a phone's button); explicit Sleep/Hibernate/Shut down still do that.
  Any key or the pointer also wakes it. After touch-off came in, he chose that a press on a dark screen
  only wakes it when unlocked too (the button may be the only way to wake a tablet).
- **Touchscreen and pen off while the screen is dark** (owner, after the live round; plug-ins 0.5.28): every
  screen-off, the idle timer's too, and the pen with the finger (both his picks). kite-power-key switches
  touch, tablet and tablet-pad devices off at libinput (`set_enabled(false)`), so a touch neither acts nor
  wakes the screen; keys, the touchpad and the power button still wake it.
  **Checked live on the Fujitsu (2026-12-12, after a sign-out: Wayfire keeps an unloaded plug-in's old code
  mapped, so a reload is not enough):** locked and unlocked, touch and pen did nothing on a dark screen; the
  compositor had the Wacom pen and finger devices (event3, event4) open while lit and closed while dark
  (`/proc/<wayfire>/fd`); the power button on a dark unlocked screen only lit it (no lock, no menu); a key or
  the touchpad woke it as meant. The idle timer's screen-off was not waited out (same signal path).
- **New plug-in kite-power-key** (README section): press/release with `screen_was_off` and `held_ms`, and
  `screen-off` until the next input. The shell (`KeyWatch`) uses it when it is loaded and falls back to
  Wayfire's key binding (press only, no screen off: "Ask me" sleeps on the lock screen as before, "Lock"
  only locks). Logic in `Presses`, `press_action`, `key_event`, `reports_holds` (tests/shell/
  test_power_choices.py), the plug-in's rules in `kite-power-key-state.hpp` (tests/power-key-state.cpp).
- **Live on the Fujitsu (owner, 2026-12-12):** one press (lock, then screen off), any input waking it,
  and the lock-screen press all worked; **two presses did not**: a kernel-level evdev watch showed the
  firmware passes on at most one press every ~1.8 s (six presses, 1.8 to 3 s apart, while he
  double-pressed fast and slowly). His choice: keep "twice" only where it works, learned like the hold
  So this Fujitsu offers one press only.
- **Checked:** tests/shell with a pytest stand-in (pytest is not on the Fujitsu): test_power_choices,
  test_settings_gaps, test_rotate_turn 71 passed; the rest of tests/shell has the same failures with and
  without the change. The C++ (plug-in and its test) has not been compiled yet: no compiler here, it
  needs build-compositor.yml on the pushed branch. **Not yet tried live.**
- **Battery:** nothing new runs while idle; a press starts at most one GLib timer (gone within 1.5 s); the
  plug-in compares one key code per key event and listens to seat activity only while it holds the
  screen off.

## Lock screen drawn before sleep and hibernate (2026-12-12, kite-shell, not released)

Owner: after a hibernate on the Fujitsu, the last desktop picture stood frozen on the screen before the lock
screen came up; "do the same for sleep".
- **Cause:** `swayidle before-sleep` waits for `kite-lock`, which returned on the compositor's
  ext-session-lock "locked" event. Wayfire 0.9 sends that once the lock windows are handed over, before a
  frame showing them has reached the screen: measured live on the Fujitsu, the first lock frame was
  presented **482 ms after "locked"**. Sleep and hibernate went ahead in that gap, so the display (and the
  hibernate image) still held the desktop, shown again on waking until Wayfire drew its next frame.
- **Fix:** `kitelock/covered.py` (no GTK): "covered" = "locked" AND a presented frame of every lock
  window (GTK frame timings: complete with a presentation time from wp_presentation), or `LIMIT` = 2 s after
  "locked" for a display that is off. `kite-lock` sets its D-Bus `locked` state and tells the caller only
  then, and logs `kite-lock: covered, drawn, N ms after locked` to `~/.local/state/kite/lock.log`. Covers
  Sleep, Hibernate, the lid and the power button alike (all go through `before-sleep`).
- **Checked:** tests/shell/test_lock_covered.py, 17 tests; the other lock tests unchanged (stand-in runner,
  no pytest on the Fujitsu: 3 failures in test_lock_logic/test_lock_media, the same on HEAD). Live on the
  Fujitsu: the repo's `kite-lock` returned 776 ms after it was started, "drawn, 482 ms after locked".
  **Not yet seen across a real sleep or hibernate** (needs the package installed, or the repo's
  `kite-lock && systemctl suspend`).
- **Battery:** nothing while idle; while a lock starts, a GTK tick callback per lock window runs until its
  first frame is presented (half a second here, never more than 2 s), and one GLib timer.
- **Stop signal (same day, after the greeter's slow-shutdown fix):** the lock screen's SIGTERM/SIGINT/SIGHUP
  handler ran at `GLib.PRIORITY_HIGH`, like kite-greeter's; with PyGObject 3.50 a `Gtk.main_quit()` from
  there never returns, so a lock screen told to stop stayed, frozen. Now `PRIORITY_DEFAULT`
  (tests/shell/test_lock_signals.py, reusing test_greeter_signals' checker; fails on the old line). Live on
  the Fujitsu: SIGTERM ended the repo's lock screen in 108 ms, the watcher started a new one ("ended while
  locked ... starting it again in 0.5 s", drawn 446 ms after locked), the screen stayed locked throughout.

## Shut down and Restart from the login screen: 90 s faster (2026-12-12, kite-shell 2.1.27, not released)

Owner: on the Fujitsu, Shut down or Restart chosen on the login screen took a very long time.
- **Cause, from the journal** (`journalctl -b -2`, a Restart from the login screen at 04:40:52): greetd
  and every service stopped within a second, then `session-5.scope` (the `_greetd` session) waited until
  `04:42:23 session-5.scope: Stopping timed out. Killing. ... Killing process 3687 (kite-greeter) with
  signal SIGKILL`: the full 90 s of `DefaultTimeoutStopSec`. Shutdowns from the desktop (boots -1, -3,
  -4) took 6 s or less; the phone, NetworkManager, Bluetooth and the swap file played no part.
- **Why kite-greeter outlived SIGTERM:** it quit from `GLib.unix_signal_add(GLib.PRIORITY_HIGH, ...)`.
  With PyGObject 3.50 (Debian 13), `Gtk.main_quit()` from any source of higher than default priority
  leaves the overridden `Gtk.main()` waiting on a futex for ever (a 10-line script does it every time; a
  high-priority timeout too, so it is the priority, not the signal; default priority, an idle, a plain
  `GLib.MainLoop` or the raw `gtk_main` all return). The handler ran (greetd got `cancel_session`) but
  the program never ended. Reproduced with the repo's greeter in a nested `cage` against the mock greetd.
- **Fix:** kite-greeter registers SIGTERM, SIGINT and SIGHUP at `GLib.PRIORITY_DEFAULT`, as every other
  KiteOS GTK program already does. With it the greeter ends within a second and still cancels the attempt.
- **Tests:** tests/shell/test_greeter_signals.py: the program's signal sources read from its source (no
  GTK); Gtk.main() returning after SIGTERM; `kite-greeter --window` against the mock greetd, asked for a
  password, then SIGTERM: ends with 0 within 10 s and greetd got `cancel_session`. The last two need a
  display and skip without one (tests/test-shell.sh runs with none). With the stand-in runner: 4 passed
  with a display; against HEAD's greeter the source check and the end-to-end test fail.
- **Ships in** kite-shell 2.1.27 (already above the released 2.1.26; nothing on disk to migrate: the
  greeter is started afresh by greetd). **Not yet seen** across a real shutdown from the login screen
  (needs the package installed); then `journalctl -b -1 | grep session-` should show no "timed out".
- **Same trap elsewhere:** `kite-lock` (`on_signal` → `leave` → `Gtk.main_quit`, also `PRIORITY_HIGH`)
  will hang on SIGTERM the same way; left for the lock-screen work. `kiteshell/app.py` (Gtk.Application,
  checked with the same kind of script: it quits) and `kiteshell/oskview.py` (a plain MainLoop) are fine.
- **Battery:** no change.

## Small windows: every KiteOS app down to 360 x 400 (2026-12-12, kite-shell 2.1.27, kite-storage 1.3.4, kite-system 1.5.8, kite-phone 1.3.5, not released)

Owner: "make all kite apps minimum width and height as low as it can be so that this distro can running
on many resolution ... make it still usable". Target agreed with him: **360 x 400 logical px, title bar
included** (`kiteui.SMALLEST`): a phone's width, two apps side by side on an 800 px screen, 1280 x 720 at
150 %, 1024 x 600 netbooks. Side bars: his pick, "hide behind a menu button" (Windows 11 Settings narrow).
- **Measured, not guessed:** an off-screen probe (a `sitecustomize.py` that stubs `Gtk.Window.show` and
  reads every window's preferred width and height-for-width, wide and with each `SideLayout` forced
  narrow) and, on screen, the compositor's own `min-size` (`kite-wf call window-rules/view-info`).
- **Minimum size before → after (w x h):** Phone 1191 x 232 → 302 x 270; Music 1044 x 460 → 308 x 340;
  Files 880 x 312 → 360 x 312; App Centre 800 x 374 → 259 x 179; Preview 723 x 255 → 330 x 255;
  Settings 720 x 480 → 356 at most (Keyboard page) x 68; Task Manager 642 x 497 → 272 x 220; Screenshot
  560 x 351 → 301 x 68; Terminal 526 x 60 → 326 x 68; Text Editor 482 x 121 → 326 x 129; Camera
  381 x 113 → 328 x 113; Drivers 322 x 60 → 225 x 68; Calculator 316 x 588 → 316 x 396; Video
  259 x 255 → 330 x 255 (up on purpose: at 259 its control card stuck out of the window).
- **kiteui (shared):** `SideLayout` (side bar beside the page while the page keeps `PAGE_ROOM` 420 px,
  else behind a ☰ title-bar button, sliding over a dimmed page; a row, Escape or a click on the page
  closes it; `kite-narrow` class on the window); `Reflow` (a row's control goes under its words;
  `kiteui.Row` uses it); `Wrap` (buttons go on to new lines); `Squeezer` (first child that fits);
  `choice_or_list` (pill group → drop-down); `fit_to_screen` + `Window.do_show` (never opens larger than
  the screen); `page()` columns shrink below their width; the title-tab strip shrinks to the chosen tab
  (`TAB_ACTIVE_MIN` 150 → 130); empty states wrap and centre.
- **Per app:** Settings rows reflow, drop-downs 240 → 180 and sliders 220 → 140 at the least, Battery's
  mode tabs become a drop-down; Files: places in a SideLayout, search collapses to a button below 560,
  command row icon-only then overflow menu, Details hides Type, Size, Modified in turn, preview pane steps
  aside; Music: player bar goes to three lines below 602 px, album header cover 168 → 96, columns hide;
  Video: volume into a pop-over below 560; Preview: title-bar buttons fold into More one by one, markup
  bar two lines, side columns slide over; Camera: title shortens; Screenshot: pages shrink and scroll,
  choices become drop-downs, preview drawn to fit; Text/Terminal: fields shrink, Terminal's Preferences
  move to the right-click menu when narrow; Calculator: keys down to 32 px tall, display 40; Task Manager:
  the rail lies over the page when narrow, process columns give way by importance, Performance tiles
  become a drop-down; App Centre: SideLayout, rows reflow, featured cards in a FlowBox, disk cards stack;
  Drivers: buttons wrap; Phone: column in a SideLayout, title tabs → drop-down, page heads fold into menus.
- **Older kite-shell:** App Centre and Drivers (which do not depend on kite-shell) fall back to their plain
  GTK look when kiteui lacks `SideLayout`/`Wrap`; kite-phone now depends on kite-shell (>= 2.1.27).
- **Tests:** tests/shell/test_kiteui_small_windows.py (9) and test_files_small_window.py (7); two tests
  adjusted (title-tab touch test window given room for two tabs; video `controls_narrow`). Whole
  tests/shell with the stand-in runner: 2,493 passed, 4 failed, the same 4 as a HEAD snapshot
  (test_existing_apps driver data, test_media_parse, test_quick_refresh, test_theme_mode).
- **Seen on screen** at 360 x 400 for all 14 apps (contact sheet in the session) and at normal sizes for
  each, compared with HEAD. **Not seen:** Phone pages with a real phone (privacy), real-phone menus,
  every Settings page by eye at 360 (measured only), larger text sizes (1.25/1.5 will raise some minimums;
  Calculator has 4 px to spare at 400 tall).
- **Known limits:** Task Manager's rail drawer and Preview's side columns have no dimmed page, so a click
  on the page does not close them (their own buttons do); Screenshot's Take button is below the fold at
  400 tall; Music at 360 x 400 shows about four song rows (the three-line player bar takes 110 px).
- **Battery:** none. Layout changes only, decided in size-allocate (idle callbacks, no timers).

## Covered windows rest (2026-12-12, kite-shell 2.1.28, kite-wayfire-plugins 0.5.29, not released)

Owner: "check the battery usage here, what can we optimize?", then "find deeper" and "build it". Found on
the Fujitsu FARQ27011 (i5-1145G7): since power-on the package had **never reached PC9/PC10** and the display
**never entered DC5/DC6** (`/sys/kernel/debug/pmc_core/package_cstate_show`, `i915_dmc_info`); battery
history: 6-9 W most of the time, under 4 W only 3 % of it. Cause: the screen redrew ~60 times a second at
idle (753 i915 interrupts/s, Wayfire 172 wakeups/s) because **Brave, fully covered by Claude, was still
animating a page**. Minimising Brave: 0 and 0. Wayfire 0.9 sends a surface `wl_surface.frame` only where
it is visible and clips its damage to that, but subtracts the windows above by their opaque regions only
with `workarounds/enable_opaque_region_damage_optimizations` (default off), so every window on the
desktop counted as visible (`src/view/wlr-surface-node.cpp`, `compute_visibility`, `on_surface_damage`).
- **wayfire.ini** (kite-shell): the option on. `kite-session` rebuilds `~/.config/kite/wayfire.ini` at
  every sign-in, so updated machines get it after the usual sign-out; no migration. Tried live on the
  Fujitsu through `wayfire/set-config-options` (Brave covered by Claude, 30 s idle, nothing touched):
  **753 → 91 i915 interrupts/s, Wayfire 172 → 22 wakeups/s, Brave's GPU time 2 % → under 0.05 %.**
  The remainder is Claude's own drawing (or its corners, outside its opaque region).
- **kite-preview.hpp** (plug-ins 0.5.29): a preview builds its own render instances, which never had
  their visibility computed; with the option on, a fully covered window would have got no frame
  callbacks while its taskbar peek, Alt+Tab card or Task view snapshot was shown, so the picture froze.
  `refresh()` now computes the whole window as visible for its instances, which keeps the window drawing
  for as long as the preview lives (all three users make previews only while they are on screen).
  kite-shell Depends `kite-wayfire-plugins (>= 0.5.29)`.
- **Tests:** tests/shell/test_covered_windows.py (3, passed with a plain runner; pytest is not on the
  Fujitsu). build-compositor.yml run 48994829844 on wip/covered-windows-rest: green.
- **Checked live on the Fujitsu after a sign-out** (plug-ins 0.5.29 from that run, the option through
  `kite-shell-config set` while kite-shell was still 2.1.26; a local page animating every frame in
  Brave, exactly behind Claude; `kite-peek/show` over IPC): Brave covered, idle: **4** i915
  interrupts/s, Brave's GPU ~0; its taskbar preview shown: Brave drawing (4.3 % GPU), so the preview
  is live; preview hidden: **0** interrupts/s.
- **Caveat (Wayfire's own note):** an app that marks a region opaque but draws it translucent would hide
  the window under it from updates there. GTK, Chromium and Electron set opaque regions correctly; frosted
  KiteOS surfaces are layer-shell (blur), not opaque.

## Phone windows keep drawing under their own picture (2026-12-13, kite-wayfire-plugins 0.5.32, not released)

Owner, on the Fujitsu: a phone app's window could not be resized (the picture stayed at its first size)
and Edit keys... from the title bar's keyboard button never showed. Both since covered windows rest
(2.1.36). Cause: `kite-phone-window` draws the phone's picture with GStreamer's waylandsink on an
**opaque subsurface covering the whole GTK window**, so with
`enable_opaque_region_damage_optimizations` Wayfire subtracts it from the window under it, finds
nothing visible and sends that window no `wl_surface.frame`. GTK 3 lays out and draws only when a
frame callback comes: the configure for the new size was never applied (no size-allocate, no
RESIZE_DISPLAY to the phone; the phone's virtual display stayed 392 x 776 under a 588-wide window) and
the key editor, a subsurface of the window, never appeared because the window never committed again.
The picture kept playing because it is the subsurface's own. Mapped keys themselves worked.
- **Proof, live on the Fujitsu** (instrumented copy of the window from a scratch folder): with the
  picture rectangle 2 px short of the window's bottom, the resize reached the phone at once
  (598 x 667) and the editor showed with its markers; a plain GTK window resized fine.
- **Fix** (`src/kite-phone-frames.hpp`, part of kite-phone-keys, so no wayfire.ini change): after every
  commit of a phone window's own surface (`is_phone_view`), its frame callbacks are sent 16 ms later
  (`wlr_surface_send_frame_done`; a callback Wayfire already sent is gone, so a visible window sees no
  change). Battery: nothing while the window's GTK side is still (almost always: the picture is the
  subsurface's); one timer per GTK commit while it resizes or the editor is open.
- **Tests:** tests/shell/test_covered_windows.py 4/4 with a plain run; build-compositor.yml run
  49099668342 on wip/phone-frame-callbacks green (meson 12/12). That build is installed on the Fujitsu;
  after a sign-out the owner checked resizing and Edit keys: "all works".
- **Ships** in the next full release as kite-wayfire-plugins 0.5.32 (build-compositor.yml first).
- QR pairing, reported in the same breath, worked in a live try (an Infinix X6886 paired from its
  `_adb-tls-pairing._tcp` announcement and connected); the earlier failure was not seen.
- **Battery:** saves; nothing new runs. Covered windows stop drawing (and stop making the compositor
  draw) until part of them shows again.

## Screenshot: a long screenshot fits the window (2026-12-13, kite-shell 2.1.29, branch wip/screenshot-fit, not released)

Owner: "on screenshot app when take long screenshot, just fit that in the window instead of scrolling".
- **Cause:** the result page's picture always asked for its full fitted size (up to 480 x 270) and the
  page scrolled whenever the window was shorter than picture + caption + buttons. After a capture the
  window keeps the capture page's height (about 351 at 640 wide), so a tall capture was cut off at the top
  with a scroll bar; and it was loaded at 480 x 270, so it stayed tiny in a big window.
- **Fix:** the result page never scrolls (`page(..., scroll=False)`); `Picture` fills the room left
  (down to `MIN_HEIGHT` 64) and draws the whole screenshot fitted inside it, never larger than the
  screenshot itself; loaded at up to 1600 x 1600 so it stays sharp when the window is bigger.
- **Checked on screen** with a 1080 x 4200 test picture fed to the result page (no capture taken): at
  640 x 351 the old page scrolled and cut the top, the new one shows it whole; 360 x 400 and 700 x 760
  fit too (it grows with the window). The result page's minimum height is now 239 (it was 68 with the
  scroll), still within 360 x 400.
- **Tests:** test_apps_screenshot.py adds a source test for the no-scroll result page; screenshot (9),
  screen recording (56) and tooltip tests pass.
- **Battery:** none.

## Tablet layout (2026-12-13, merged to v2.x, not released: kite-shell 2.1.30 (with the screenshot fix above), kite-wayfire-plugins 0.5.30)

Owner: a tablet layout with the tray, clock and notifications in a status bar along the top "like android";
then "learn from android tablet, dont want half bake layout", "utilize mika for top bar and shade" and
"please be an ui/ux expert, i dont want weird ui". Modelled on Android 16's dual shade.
- **When** (`kiteshell/tabletlayout.py`): on by itself in tablet mode (tablet.py's IO.osk calls
  `tabletlayout.set_auto`), and the **Tablet layout** tile in Quick settings switches it by hand until tablet
  mode next changes (as the Keyboard tile). `kite-shell-action tablet-layout` does what the tile does.
  Nothing is saved.
- **Status bar** (`kiteshell/statusbar.py`, namespace `kite-statusbar`, 30 px (32 and 28 tried) with an 85 % tint over its Mica (70 % tried and dropped), TOP layer, exclusive zone):
  left the bell (unread count as the taskbar's, crossed out with Do not disturb), then up to three icons
  of the apps with notifications in the list, each its own icon in its colours (the
  generic app icon when it has none; monochrome Android-style icons were tried first and dropped by the owner) and a dot
  for more; the date and time in the middle; the taskbar's own Tray
  (moved over) and the status icons on the right, Do not disturb's bell first. The bell with the app icons,
  the clock and the status icons are groups with the taskbar's hover pill, kept while their shade is open.
  Landscape and portrait alike (owner): a finger's tap or pull on the left 35 % pulls down the
  notifications alone, on the middle 30 % the calendar alone, on the right 35 % Quick settings. In
  landscape the notifications are a column at the left; in portrait every shade is a centred column 90 % of
  the screen's width (`popup.PORTRAIT_SHARE`; owner: not the whole width, then "more wider"). The keyboard shortcut still opens both
  parts (portrait: the date and this week over the list). A mouse click opens the taskbar's pop-ups instead, sliding down
  from behind the bar their whole height (owner: "like the animation for calendar"; popup.py's drop
  surface, 220 ms in, 160 ms out) under the group clicked, as tall as they are (`from_top` in popup.py; owner: "click will
  simply bring popup", "popup from the topbar"); Quick settings' card then has the shade's order; the bell's click drops the
  notifications alone, the clock's the calendar alone (owner: "separate notification and calendar").
  A tap on a tray icon stays that icon's. The taskbar (panel.py `apply_layout`) hides its right end and Show
  desktop and keeps Start, Task view and the apps; all back as before when the layout ends.
  A soft 16 px shadow (eased fade, `shadow_stops`) lies under the bar (a see-through strip in its surface that lets clicks through;
  owner: "give some shadow from top bar").
- **Quick settings in pages** (owner: "paginated quick setting into 3*3", the taskbar's card too): tiles
  on pages of nine (`quick.tile_pages`) in landscape only, every tile at once in portrait (owner; the first
  try had it the other way round), turning up and down (owner: "make the pagination vertical"),
  every page as tall as a full one, a swipe up or down, the wheel or a dot (a column at the tiles' right
  edge) turns the page, back to the first at every opening; in the shade a swipe up over the tiles pages
  them instead of lifting it. As the calendar's month: the pages' event box has its own window (else the
  wheel over a tile never reached it) and the swipe is never claimed (a claim halfway lost to the tile's
  own touch: "bit hard to swipe"); the page turns on the lift and that touch taps no tile.
  The bar's shadow is drawn again along the top of a shade's backdrop (the shade's surface covers it).
  A full-screen window covers the bar and its shadow (checked with `wm-actions/set-fullscreen` on Brave);
  brought in over one by the top edge, the bar comes without its shadow (owner).
- **Shades** (popup.py, shade mode, namespace `kite-shade`): the same pop-ups, their card moved into a
  surface over the whole screen under the status bar (exclusive zone -1: over the taskbar too), coming down
  from the top with the finger (open past a third or flicked), closed by a swipe up that follows the finger
  from anywhere on it (owner; not over the month, which pages), a tap on the backdrop (on the lift),
  Escape or Back; OVERLAY over a full-screen app. Notification shade (clock.py `arrange`): landscape, the
  notifications a 560 px column at the left, only as tall as they are, and the calendar column (380 px) at
  the right (owner swapped them after trying the other way round); portrait, the date and this week on top (chevron for the month), the list under it. Quick
  settings: top right (full width in portrait), sliders above the tiles and Now playing under the card.
  A notification in the list swipes away sideways (`clock.swipe_dismisses`). Over the notifications a
  large time and the date, as on iOS, with room round it (`shade_clock`, a wake on the minute only while
  it shows; owner). In
  portrait the calendar's day cells grow square with the column (`portrait_day_side`; owner: "higher,
  maintain aspect ratio").
- **Mica** (owner's ask): the status bar and the shade backdrop paint the frosted wallpaper
  (`mica.paint_at`, new; their place on the screen is known, no Follow), the backdrop fading in with the
  shade, 16 % darker; the live blur is **not** used for them (wayfire.ini [blur] unchanged).
- **Smooth slide** (owner: "why animation when open shade not smooth?"; measured with frame times):
  3–6 frames 50–85 ms apart, the backdrop alone 55 ms a frame (Mica's small picture scaled to the whole
  2x buffer every frame; GTK draws at 2x on the 1.25x screen). Now `mica.screen_surface` makes the
  darkened backdrop once per wallpaper, screen and scale at device pixels (10 ms to blend, 1:1), it fades
  in ahead of the card (`backdrop_level`, all there by 60 % of the slide, then not redrawn), and the cards
  drop their soft shadows while they move (`.sliding`): 60 frames a second after the first. Later (owner:
  the shadow "looks weird", it popped back on landing) a shade's cards have no drop shadow at all, only
  the glass edge's shine, as Android's flat cards on the scrim.
  Closing (owner: "close animatiion?") took 90 ms, five frames; now 220 ms the whole way, speeding up as
  it leaves (`ease_in`), its share when part way (`shade_ms`); opening 260 ms, slowing as it lands.
- **Pop-ups** (notify.py `place_window`): in the tablet layout they drop in at the top centre under the
  date and time, newest nearest the bar, 16 px corners; swipe up = put away (stays in the list), sideways =
  dismissed (`swipe_outcome`). While a shade is open they are put away and new ones go straight to its list
  (`shade()`), so nothing shows twice.
- **Full-screen apps** (kite-edge 0.5.30, written by a sub-agent; built and its tests, the top-edge ones
  included, green in build-compositor.yml run 49013596900 on v2.x, 2026-12-13; not tried on the device): new IPC
  `kite-edge/top {"on": bool}`; the top edge is recognised only while it is on (the shell asks for it while
  the layout is in force and the bar is not already showing) and the topmost window is full screen. The
  shell (gestures.py) then brings the bar in over the app for 3 s (`statusbar.reveal`); a pull on it opens
  a shade over the app. The shell works without 0.5.30 (no top edge; Depends stays >= 0.5.29).
- **Checked live on the Fujitsu** (the repo's shell run in place of the installed one, then put back;
  screenshots): status bar, pop-ups at the top, both shades in landscape and portrait (screen turned with
  `output:eDP-1/transform` through IPC `wayfire/set-config-options` and back: **don't do that** on a
  machine in use, IPC-set options are locked against wayfire.ini until Wayfire restarts, which stopped
  auto-rotate (kite-shell-config writes the file) until a sign-out; turn it with `kite-shell-config set`), Mica, the new notification while a shade is open, the way back to the
  desktop layout. **Not tried:** pulls, swipes and taps with a finger (only the shell actions and the
  pointer), the keyboard coming off, Reduce motion, dark mode, the top edge (needs the plug-in build).
- **Tests:** tests/shell/test_tablet_layout.py (38) with a pytest stand-in (no pytest on the Fujitsu);
  test_frosted_taskbar and test_edge_swipes adjusted; tests/edge-swipe.cpp has top-edge cases (CI only).
  The rest of tests/shell: the same failures as a HEAD snapshot (the stand-in's missing fixtures).
- **Battery:** nothing new while idle: the clock is the taskbar's (one wake a minute), the icons follow
  signals already listened to. Mica's picture is made once per wallpaper and screen size (a thread) and
  drawn as one small scaled picture per redraw, cheaper than the live blur the plan first used. A shade
  draws only while it moves. The top edge costs one full-screen check per touch-down in the top strip.

## Auto-rotate: the accelerometer claim is sent again when it times out (2026-12-13, kite-shell 2.1.33, not released)

Seen on the Fujitsu FARQ27011 in freshly started test shells: `kiteshell.tablet: accelerometer: Timeout was
reached` at start and again after `rotation_unlocked` went false -> true. The shell then never read the
first orientation (the screen turned only at the next PropertiesChanged, if the proxy took the claim late).
- **Cause (outside the shell):** iio-sensor-proxy 3.7 answers `ClaimAccelerometer` on its one thread, and
  only after a synchronous polkit check (`polkit_authority_check_authorization_sync`, action
  `net.hadess.SensorProxy.claim-sensor`, added in 3.4) and, for the first client, after switching the sensor
  on. On the Intel sensor hub that takes 0.2 s for the accelerometer and 0.7 s for the compass here, every
  time it was measured (cold claims, release-then-claim with 0-3 s gaps, a fresh shell start, a probe on
  the proxy for ~10 min); the shell waited only 5 s, so whatever slows polkit or the hub at that moment
  (session start, other shells coming and going) is enough. Not the call flags, not the bus connection:
  a Claude-started process has no logind session, yet polkit falls back to the display session and
  allows it in 4 ms. `gdbus call` "returning at once" was a claim made while another client already held
  the sensor (no power-up then). The proxy's and polkit's own logs need root (journal), not read.
- **Fix** (`kiteshell/tablet.py`, `Sensor`): the claim waits 10 s (it is asynchronous, nothing waits on
  it); a claim that times out, gets no reply or finds the proxy not on the bus is sent again after 1, 3,
  10 and 30 s while rotation is still on (`claim_retryable`, `CLAIM_RETRY_S`); a second claim from the same
  client is a no-op for the proxy. A refused claim is not repeated. Release cancels a waiting retry; the
  late answer of an older claim is ignored (serial). The orientation is read after the claim that worked.
- **Checked:** tests/shell/test_tablet_claim_retry.py (8, on a fake bus; 6 of them fail on the old code),
  test_tablet*, 81 in all, with a pytest stand-in that sandboxes HOME and XDG_*; the rest of tests/shell:
  the same 33 stand-in failures as HEAD's tablet.py. Live on the Fujitsu with the patched module against
  the real proxy (claimed, orientation read at once) and against a missing proxy name (retried, then gave
  up). The timeout itself could not be made to happen again, so the retry has not run against a slow proxy.
- **Battery:** nothing while idle; only after a failed claim, at most four one-shot timers.
- **Version:** 2.1.33 because wip/osk-mica has 2.1.31 and the tablet-dock work 2.1.32; take the next free
  number at merge time.

## On-screen keyboard Mica (2026-12-13, merged to v2.x, not released: kite-shell 2.1.34)

Owner: "put mica effect on on screen keyboard". The strip under the keys
(kiteshell/oskview.py, Board.paint_mica) is now Mica, as the status bar and
the taskbar: the screen's wallpaper, frosted (kiteshell/mica.py), under
`osk_glass` (osk.css: `alpha(@shell_surface, 0.85)`). The picture stays still
on the screen while the board slides over it (drawn at `top - offset`, so
every frame is a whole-pixel copy). The keyboard window works the strip's copy
out once per wallpaper and screen size (`mica.screen_surface`, at start-up in
warm() and on each show), so a frame only copies it. The lock and login
screens' board (kitelock/keyboard.py) sets no Mica and keeps its plain strip,
as does a keyboard whose frosted picture is still being made (it is redrawn
when it is there). Keys stay opaque.

Checked: tests/shell/test_osk_mica.py (6, draws the board off-screen: tint,
picture through it, still while sliding, plain strip without Mica); the other
keyboard and Mica tests pass. Run on the Fujitsu from the branch's code (not
installed, state file in a scratch folder): the frosted wallpaper shows under
the keys. Not tried: the real kite-osk after an install, dark mode, a rotated
screen, a second screen. Owner looked at it on screen and kept the 85 % tint.
Branch wip/osk-mica carried 2.1.31; v2.x had 2.1.33 (auto-rotate) by the
merge, so the merge is 2.1.34.

## Floating keyboard (2026-12-13, merged to v2.x, not released: kite-shell 2.1.34)

Owner: "add a toggle for floating keyboard, where the key is divided into 2 for
thumb reachability". His picks: one full-width Mica strip whose keys part into
two halves at the screen edges, with a gap between (not two floating panels;
the windows still make room above the strip as before); a switch on the board
plus Settings > Keyboard > Floating keyboard; split in portrait too. After
trying it he moved the switch ("put the toggle somewhere else"; his pick: a
small round button above the board's top-right corner, in the clear space the
board keeps for key pop-ups) and asked for the page to stay ("make 123/symbol
mode sticky, dont change to abc mode directly after a key").

- Model (oskmodel.py): `split_at(row)` parts a row at its first key whose
  middle lies right of five units (`qwert | yuiop`, `asdfg | hjkl`,
  Shift `zxcv | bnm` Backspace); `layout(page, split)` gives, split, two
  space bars parting at 5.5 units (the bottom row is otherwise as before, the
  space bar centred); `row_rects(..., middle)` moves the right half;
  `split_button()` places the round switch (radius 0.42 key heights, at least
  34 px across, right edge, a gap above the board) and `split_button_hit()`
  takes a gap round it; `split_sizes()` keeps
  the keys no bigger than one piece, each half within SPLIT_HALF_MM (95 mm)
  when the screen's size is known (else 34 % of a landscape screen), the gap at
  least 16 % of the width, and spans the screen. `board_height()` is shared.
- View (oskview.py): the button (Board.draw_split_button: Mica under the glass
  tint, a soft shadow, the keyboard picture: two halves = tap to split, whole =
  tap to join) acts on press, before any key, and is added to the window's
  input region (the rest of the clear space still lets taps through); no timer
  (its picture changing is the feedback). `Keyboard.set_split`
  re-plans, re-makes the Mica strip, redraws and, when the height changes
  (portrait), tells the taskbar (state file). Saved as `kite-shell osk_split`
  through kite-shell-config (not waited for); Settings' switch is followed
  while the board is up through shellconf's shared watch (inotify, no timer).
- Where the button goes depends on the layout (owner: "please mind the right
  taskbar content when we're not in tablet mode"): in the tablet layout it
  floats above the board's top-right corner; in the desktop layout the
  full-width taskbar sits just above the board (tray and clock at its right
  end), so it goes inside the strip, level with the top row: right of the keys
  in one piece (Keyboard.plan narrows the board on a screen without that
  margin, `button_room()`), in the middle of the gap when floating. The shell
  tells kite-osk the layout: osk.py `tell_layout()` writes "tablet" or
  "desktop" to `$XDG_RUNTIME_DIR/kite/osk-layout` at start and on every
  kiteshell/tabletlayout change (only when it differs); kite-osk reads it as the
  board opens and watches it (inotify). Missing file (an older shell): desktop,
  the placement that is always clear of the taskbar.
- The tablet layout's dock lines its open/close keyboard button up with the
  switch (owner: "for keyboard button, please align that with dock when
  keyboard hide, and align with split keyboard button when show"; asked by the
  tablet-dock session): while the board is up in the tablet layout kite-osk
  writes `$XDG_RUNTIME_DIR/kite/osk-split-button`, one line "ABOVE RADIUS
  SIDE" (logical px: the switch's centre above the strip's top, its radius,
  its edge gap from the right edge; oskmodel.format_split_button), written as
  it opens and on any change, removed as it starts to close, in the desktop
  layout and when kite-osk ends. The dock reads it (wip/tablet-dock).
- The lock and login screens' board (kitelock/keyboard.py) sets no on_split:
  no button, never splits.
- Sticky page: a text field reports its kind (content_type) again after every
  change it commits, and `Keyboard.content` used to put the board back on the
  field's first page each time, so letters came back after every number or
  symbol. Now only `activate` (a field takes the focus; it always says kind 0,
  the real kind follows as content) or a content report with a different kind
  picks the page (`Keyboard.field_page`).

Checked: tests/shell/test_osk_split.py (14: halves, units on every page,
the row as before, sizes on seven screens, geometry at the edges, the
button's place and hit area, a tap on it types nothing and calls the
keyboard, no button without a switch, drawing, wiring, Settings, the page
staying after a key, the switch clear of the keys and the taskbar in both
layouts, the layout file, the place published for the dock); 170
keyboard/Mica/tablet tests pass. Live from the
branch's code on the Fujitsu: the key version in portrait (and, by his own
hand, under the tablet-dock session's shell with KITE_OSK_BIN), the button
version in landscape (preview). Not tried: the button and the sticky page
under a real finger, the Settings switch while the board is up.

## Tablet layout: dock and floating keyboard button (2026-12-13, merged to v2.x, not released: kite-shell 2.1.35)

Owner: "on tablet mode, make the taskbar into dock like mac os, as for the keyboard toggle button, make it
floating on the right side". (A Mac layout for the desktop was dropped on 2026-12-10; this is the tablet
layout's taskbar only, asked for by the owner.)
- **Dock** (panel.py `set_dock`): in the tablet layout the bar is a rounded glass box (radius 16) only as
  wide as Start, Task view and the apps, 8 px above the bottom edge, 60 px tall with 36 px icons on square
  52 x 52 buttons, its corners concentric with the hover pills (4 px round every pill with the border,
  12 px round every icon, radius 12 + 4 = 16; owner: "make dock rounded align with content", "padding
  more symmetrical") (`Taskbar.set_icon_size`), the taskbar's own glass (the compositor's blur under the 85 % tint;
  owner: "why dont use one like the taskbar ... instead of mica.py"), always centred. The
  window and its exclusive zone grow to the dock's 68 px (`self.height`, `autohide.HEIGHT`, the desktop
  icons' reserve); only the dock takes the pointer. No outer shadow on the dock or the floating button:
  the bar's see-through window is not cleared round the dock on a partial redraw, so a shadow stacked
  into a dark ring with every hover (owner: "getting weirder as I hover"). The real cause, found next
  ("the hover sometimes stuck"): GTK keeps a see-through window's last picture and draws a redrawn part
  over it, so anything see-through piled up (a hovered button left as a patch); the taskbar
  (`panel.clear_window`), the status bar and every pop-up window now clear the part they redraw first. How many apps fit: the screen less 80 px a side.
- **Dock size** (owner): Settings > Appearance > Dock size, Small / Medium / Large (kite-shell `dock_size`,
  panel.py `DOCK_SIZES`: 52/30, 60/36, 72/44 px dock/icon, tiles 4 px in, radius tile + 4; followed at
  once through shell.ini's watch, put back by `kite-shell-config reset-desktop`). "Hide the taskbar" is now
  "Hide the taskbar and dock": the dock shares the taskbar's auto-hide. When the dock is full the extra
  apps go into the "…" button, as on the taskbar (owner: fine, no shrinking like a Mac's).
  Dock size is a slider (owner, 2026-12-13): kite-shell dock_size is the dock height in px, 44-88 (the
  old words small/medium/large still read, medium = 60); panel.dock_metrics derives tiles (height - 8),
  icons, pill and concentric corner radii, applied as a style sheet of the dock's own (dock_css). The
  keyboard button is as big as the dock's tiles while the keyboard is closed. Start opens over the dock's
  middle in the tablet layout whatever the alignment (start.start_align).
  Auto-hide with the dock: hidden, the 2 px strip along the edge takes the pointer (the dock's own input
  shape had stayed, out of sight: owner could not bring it back with the mouse); up, the dock, the gap
  below it and the edge strip take it, so a pointer resting on the edge keeps it up.
  With auto-hide the bar is not lifted above the keyboard, so the floating keyboard button follows the
  keyboard up on its own lift (key_lift, the keyboard's curve and clock); over a hidden taskbar in the
  desktop layout the same floating button (44 px, bottom left) shows whenever the taskbar is hidden and
  the keyboard is switched on (owner: "make keyboard button floating like in tablet mode"), and while the
  keyboard is up, since the taskbar's own button is out of sight (owner: "when dock hide and I open keyboard, the keyboard toggle
  button is missing"; "the behaviour is the same" on the taskbar).
  Auto-hide slide (owner: "make taskbar and dock animation show hide smoothher"): the surface keeps its
  size and slides past the bottom edge on layer-shell's bottom margin (negative), autohide.TRIGGER px left
  on screen as the strip that brings it back (contents at opacity 0 while out of sight); up 220 ms ease-out,
  down 180 ms ease-in, on the frame clock, at once with Reduce motion. Before, a Gtk.Revealer re-laid the
  bar out every frame and the surface grew back from a 2 px strip as the slide began, losing frames.
  Battery: a frame-clock tick only during the slide (about 0.2 s), nothing while still.
  Task view close buttons (kite-wayfire-plugins 0.5.31, kite-scale-titles; owner: "when using touchscreen,
  in task viewer makes the close button always visible, when using mouse again make it only visible when
  hover"): while kite-touch's shield is up every window gets a close-only label (a tap closes it, before
  scale sees the tap); the mouse moving drops the shield and the buttons, back to hover only. Not compiled
  on the laptop (no toolchain): build-compositor.yml builds it; trying it needs that .deb and a sign-out.
  The dock is always centred: Settings' Taskbar alignment waits for the taskbar (Left had packed the
  dock's apps at its start with the taskbar's 8 px margin: owner saw extra space on the left).
- **Keyboard button** (`show_key_button`): a 52 px round glass button floating at the bottom left (owner
  moved it from the right) on the
  dock's middle line (its own layer surface, namespace kite-panel), shown while the on-screen keyboard is
  switched on, its keyboard glyph filled while the keyboard is up (`set_key_icon`, the shell's own
  icons/keyboard-filled-symbolic.svg; owner); on the dock's middle line while the keyboard is hidden, and
  while it is up level with the keyboard's split button and as big, mirrored at the left edge (owner), from
  `$XDG_RUNTIME_DIR/kite/osk-split-button` ("ABOVE RADIUS SIDE" px, written by the keyboard: a contract
  asked of the wip/osk-mica session; without the file it stays on the dock's line, lifted above the
  keyboard; one inotify watch on the file). Not on the dock.
- **After the platforms' guidance** (owner: "please learn ios, macos and android doc"; a research pass over
  Apple's HIG, Apple Support and Android/AOSP pages, many of which give no numbers): open apps show a small
  dot under the icon (macOS "Show indicators for open applications"; the focused one in the accent), and a
  thin divider keeps the pinned apps apart from the other open ones (the macOS and iPadOS Docks keep
  recent apps after a divider; `Taskbar.set_docked`). The keyboard button stays on the left, the owner's
  choice, although both platforms put that key on the right.
- **Checked on screen:** the dock in landscape, the floating button (Keyboard switched on for a moment and
  put back). Not tried: portrait, auto-hide, the keyboard actually up (the lift), a finger.
- **Shared with wip/osk-mica:** osk.py's `tell_layout()` (writes "tablet"/"desktop" to
  `$XDG_RUNTIME_DIR/kite/osk-layout` at start and on each layout change) taken from that branch unchanged,
  so the keyboard puts its split button above the board in the tablet layout; it needs `TABLET`, `DESKTOP`
  and `layout_path` from that branch's oskmodel (a temporary "Bridge" block on wip/tablet-dock, dropped in
  the merge: v2.x has them).
- **Branch:** a worktree (.claude/worktrees/tablet-dock) because another session had switched the shared
  checkout to wip/osk-mica with its own changes; v2.x has since taken 2.1.33 (claim retry) and 2.1.34
  (keyboard Mica, floating keyboard), hence 2.1.35 here.
- **Battery:** none new: a redraw of the dock paints one small scaled picture (Mica); the button is idle.

## Front camera left dark by auto brightness (2026-12-12/13, released in 2.1.35 and 2.2.1; the second fix is kite-shell 2.1.36)

Owner: "why is my front camera so dark?" twice. The front camera (Fujitsu `/dev/video2`, "FJ Camera") was on
manual exposure, so every app saw a dark picture. `kiteshell/camlight.py` switches the camera to manual for a
reading and puts the camera's own settings back afterwards; two ways round that left it on manual:
- **A reading stopped half-way** (ddf8e48, released in 2.1.35): kite-shell stopping or a sign-out killed it before
  its `finally`, and every later reading took manual for the camera's own setting. Fix: the settings are noted in
  `$XDG_RUNTIME_DIR/kite-camlight-videoN.json` before the change and the next reading puts back what a killed one
  left (`heal`, the note names its camera); SIGTERM/SIGHUP leave through SystemExit so `finally` runs.
- **Two readings at once** (d505038, 2.2.1, kite-shell 2.1.36): `calibrate_others` reads every camera but
  `self.camera`, which is "" when autobright uses the camera facing the user, so a calibration read the same camera
  as a normal reading; the second noted the first's manual exposure (447) as the camera's own and the notes
  overwrote each other. Fix: a per-camera `flock` (`kite-camlight-videoN.lock`), a second reading waits up to
  `LOCK_WAIT` 15 s, then gives up as busy. calibrate_others still reads that camera (now harmless, one extra reading).
- **Checked** on the Fujitsu: readings stopped with SIGTERM and SIGKILL, then healed; two readings 0.3/0.6/0.9 s
  apart (the old code interfered every time, the new one took turns, camera left on automatic).
  tests/shell/test_camlight.py (29) with a sandboxed stand-in runner (pytest is not on the Fujitsu).
- A camera already stuck before the update has no note and stays dark until
  `v4l2-ctl -d /dev/videoN --set-ctrl=auto_exposure=3` (in the 2.2.1 notes).
- **Battery:** no change (no new process; a waiting reading sleeps in 0.1 s steps for at most a few seconds).

## Front camera dark a third time: manual exposure outlived its note (2026-12-22, kite-shell 2.1.78, released in 2026.12.9)

Owner: "my front camera is too dark, please fix". `/dev/video2` (FJ Camera) was on manual exposure 446 six minutes
after a boot, with no `kite-camlight-video2.json` note and no autobright reading in this or the last session's
shell log (the Fujitsu uses its light sensor, so the camera is read only by Calibrate). camlight is the only thing
on the system that sets exposure, and 446 is one of its exposures: a reading left it some time earlier and the note
went with a sign-out or restart (`$XDG_RUNTIME_DIR` is emptied, the camera keeps its controls through both). From
then on nothing put it back, and every later reading would have noted manual as the camera's own.
- **camlight** `own_settings`: a camera found on manual exposure where its default is not gets its defaults
  (exposure, then auto mode) put back after a reading, never manual. Manual stays only where it is the default.
- **`camlight.py --unstick /dev/videoN`**: puts a manual camera back on its default mode, nothing else; run by the
  new udev rule `73-kite-camera.rules` when a capture node appears (boot coldplug, plugging in) and by kite-shell's
  postinst for cameras already stuck.
- **Checked** on the Fujitsu: `--unstick` put video2 back on Aperture Priority (manual 446 → auto, mean luma 83 in a
  dim room), left video0 alone, a second run did nothing; `udevadm verify` passes; tests/shell/test_camlight.py
  38 pass (9 new) with a sandboxed stand-in runner (no pytest here). The udev rule itself was not run by udev yet:
  it runs from the installed package, so check `auto_exposure` after the next boot.
- A program that sets manual exposure on purpose (guvcview and the like) loses it at the next boot or replug.
- **Battery:** nothing that keeps running; one short python3 + v4l2-ctl run per camera at boot and on plugging in.

## Wi-Fi channels: Intel cards on other countries' channel rules (2026-12-13, released in 2.3.0: kite-wifi-channels 1.0.1, kite-system 1.5.9, kite-storage 1.3.5)

Owner: "is it possible to connect to 5ghz wifi?", then "patch the wifi driver so it connects to any 5 GHz
channel, since Windows can", "make it persist kernel/driver updates", as an opt-in KiteOS extra. The Chromebook's
Intel 9560 (CNVi, iwlmvm) is self-managed (LAR): the firmware picks a country from nearby beacons (ID here) and
its ID table allows only 5 GHz 149–161 at 20 MHz, stricter than Linux's own regdb for ID (36–64 indoor + 149–161).
Residence4_5G (ch 44) and Residence3_5G (ch 40) were invisible; `iw reg set` does nothing on a self-managed phy
and iwlmvm's `lar_disable` parameter is gone.
- **Patch** (`usr/src/kite-iwlwifi-<ver>/kite-country.patch`, mvm/nvm.c): module parameter
  `iwlmvm.kite_country=XX`; `iwl_mvm_update_mcc` (every country change goes through it: init, the firmware's
  chub notifications, GET_CURRENT queries, resume) sends XX instead of the code it was given. Empty = stock.
- **Result on this card:** any non-ID code tried (US, AU, SG, JP) gets the firmware's world table "00": 2.4 GHz
  1–13 and every 5 GHz channel 36–165, all passive (no-IR/radar). Keeping or forcing the MCC source (BIOS) made no
  difference. Passive is enough to join an access point (heard, then joined): connected to Residence3_5G on ch 40,
  80 MHz, VHT 2x2, 650/867 Mbit/s rx/tx (Residence4 on 2.4 GHz was 65/144). Hidden 5 GHz networks cannot be found
  (no active probes), and a hotspot cannot use these channels.
- **Package** kite-wifi-channels (EXTRAS in kite-update, a "Wi-Fi channels" row in App Centre with no Open button,
  left off the ISO in build.sh): DKMS module `kite-iwlwifi` builds iwlwifi + iwlmvm + iwldvm together into
  `updates/dkms` (found before the kernel's own). `kite-prepare` (PRE_BUILD) takes the iwlwifi folder from
  `/usr/src/linux-source-<series>.tar.xz` and applies the patch; it refuses (stock driver kept, Wi-Fi still works)
  when linux-source's Debian version differs from the kernel's, when the patch no longer fits, or with Secure
  Boot on and DKMS's key (`/var/lib/dkms/mok.pub`) not enrolled (an unenrolled module would be refused and leave no
  Wi-Fi: matters for the Yoga). **Kept across updates:** AUTOINSTALL + Debian dkms's kernel/header hooks for a
  new kernel (Depends linux-headers-amd64 brings its headers), and a dpkg trigger on `/usr/src` rebuilds when
  linux-source arrives after the kernel. The country lives in `/etc/modprobe.d/kite-wifi-channels.conf`, written
  by postinst (not a conffile), removed on remove/purge. `kite-wifi-channels` status / set XX|off / apply
  (apply unloads and loads the driver: Wi-Fi drops a few seconds).
- **Costs:** about 400 MB of disk for DKMS, gcc, headers and linux-source-6.12 (154 MB download); a build is
  ~3 min on the N4020 at each kernel update. Battery: nothing runs; the card's power behaviour is unchanged.
- **Checked** on the Chromebook: built by DKMS from the package, loaded with US, 5 GHz connected as above;
  `modinfo -n iwlmvm` resolves to updates/dkms and initramfs-tools leaves wireless out, so a restart loads it.
  **Not checked:** a real restart, a real kernel update (the hooks are Debian's own), Secure Boot on the Yoga,
  install through `kite-update --add` (needs a release), App Centre row on screen.
  tests/test-system.sh: 8 new checks (417 passed; the 6 title-bar theme failures are the same on v2.x here).
- Legal note given to the owner: in Indonesia 5 GHz 100–144 is not allowed for Wi-Fi; he chose to go ahead.
- **In Settings → Network** (branch wifi-channels-settings; kite-shell 2.1.37, kite-wifi-channels 1.0.1): owner
  asked "is this have gui", then (after seeing it as a page of its own) "can we merge it into network page?". A
  "Wi-Fi channels" card between Connection details and Mobile hotspot: `kitesettings/wifipanel.py` (GTK, the
  nightpanel.py pattern) over `kitesettings/wifichannels.py` (no GTK; tests/shell/test_settings_wifichannels.py).
  Hidden without the extra or an Intel iwlmvm card. Rows: the country (subtitle: 5 GHz channels as ranges and
  "worldwide rules" for 00) with Change… (searchable list from tzdata's iso3166.tab, "The card's own choice"
  first) → `pkexec kite-wifi-channels set XX|off`; "Intel Wi-Fi driver": KiteOS build / the kernel's own and
  whether it is built for this kernel; a state row only when something needs saying (setting not in use yet +
  Restart Wi-Fi, Secure Boot without DKMS's key + the steps, not built for this kernel, switching…). Reads
  `kite-wifi-channels status --keys` (new in 1.0.1; an older one shows "Update KiteOS") when Network is shown,
  nothing while hidden. App Centre's row opens Network. The DKMS module keeps its own version (1.0.0): a package
  update with the same patch does not rebuild the driver.
  **Checked:** the card from the repo copy on the Chromebook against the live driver (screenshot, reached with a
  throwaway launcher that jumps to the row: `kite-settings` opens pages at the top); every state through
  `fill()` (test_settings_pages.py). **Not on screen:** the Change… dialog, the pkexec prompt, a real switch from
  the card.

## Firewall (2026-12-13, released in 2.3.0: new opt-in package kite-firewall 1.0.0, kite-shell 2.1.37 (its icon), kite-system 1.5.9, kite-storage 1.3.5)

A Windows-style incoming firewall as its own app, **opt-in** (owner's choice): added from App Centre's
KiteOS extras or `kite-update --add kite-firewall`, never on the ISO (`build.sh` drops the .deb from
`packages.chroot`) and never on by itself. Removing it takes its rules away; purging takes its settings.

- **Engine: one nftables table of its own, no daemon.** `table inet kite_firewall`, an `input` hook only
  (priority filter + 10, policy drop): nothing going out and nothing forwarded is ever touched, so Docker,
  VMs and the hotspot's own forwarding work as before. Always accepted: loopback, established/related,
  DHCP and DHCPv6 replies, IPv6 neighbour discovery, and virtual interfaces (docker*, br-*, virbr*, veth*,
  vmnet*, vboxnet*, podman*, …). The hotspot (`kiteap0`, or any NetworkManager "shared" connection) gets
  DNS and DHCP. Broadcast/multicast is dropped before logging, so a busy network doesn't fill the log.
  The table is replaced in one `nft -f` transaction (`table …; delete table …; table … {…}`): no moment
  without rules. Rules load from `kite-firewall.service` (sysinit, Before=network-pre.target) and again from
  the NetworkManager dispatcher on up/down/vpn-up/vpn-down (`90-kite-firewall`).
- **Public / Private per network**, keyed by the NetworkManager connection UUID. New networks are public;
  the Overview asks "Do you trust X?" once for a connected Wi-Fi or cable network it hasn't asked about.
  Private adds mDNS (Let devices find this computer), ping, and apps allowed on private networks.
- **Allowed apps**: entries are proto + port or range + where (private / all) + a name for people. Names
  never reach the rules; ports are checked (`config.parse_ports`) before anything is written.
- **Root helper** `/usr/lib/kite/firewall/kite-firewall-helper` through pkexec (polkit
  `org.kiteos.firewall`, auth_admin_keep): apply, enable, disable, network, allow, remove, option, reset.
  It validates everything, holds a lock, writes `/etc/kite/firewall.json` atomically and
  `/run/kite/firewall/state.json` (what is loaded, per interface, and any nft error). Test overrides
  (`KITE_FIREWALL_TEST`, `KITE_NFT`, `KITE_NMCLI`, …) are honoured only when not root.
- **What was blocked**: the table logs dropped new connections at most 6 a minute (burst 4).
  `kite-firewall-watch.service` (root, hardened, started by the helper only while the firewall is on; the Blocked list needs it even with notifications off)
  reads `/dev/kmsg` from its end, finds which program listens on that port via `/proc/net/*` and the
  socket inodes, and keeps the newest 50 in `/run/kite/firewall/blocked.json` (gone at reboot).
- **Notification** (`kite-firewall-notify`, user session, autostart OnlyShowIn=KiteOS): watches
  `blocked.json` with inotify. Only when a real program was listening: "python3 was blocked", buttons
  "Allow on private networks" (or "on all networks" on a public one) and "Keep blocked"; the same app and
  port again only after 10 minutes. Nothing for scans of closed ports (they appear under "Other attempts").
- **App** (`org.kiteos.Firewall`): Overview, Networks, Allowed apps, Blocked, Settings; kiteui.Window with
  the Mica title bar and a Mica side column; works down to 380 px wide (side column becomes a menu).
  Checked headless in light, dark and narrow; Mica itself needs the real desktop (no wallpaper headless).
- **Icon** `kite-firewall`: KiteOS's shield, blue, with a white brick wall (owner chose blue over orange;
  the green shield with a tick stays the "secure" status icon). Drawn in `artwork/icons/kite-icons.py` and
  shipped in kite-shell's KiteOS theme (2.1.37), not in kite-firewall, so App Centre shows it before the
  Firewall is installed; kite-firewall depends on kite-shell (>= 2.1.37).
- **Mica:** the side column has `alpha(@kite_page, 0.90)` over the Mica, as in Settings, Music and Task
  Manager; without it the bare frosted wallpaper did not match the title bar (owner saw the seam).
  Owner checked it on his screen: matches.
- **Looking at it headless:** GTK on Wayland takes its theme, font and icons from dconf, so a run with
  XDG_CONFIG_HOME in a scratch folder falls back to GNOME's Adwaita look. Link `~/.config/dconf` into the
  scratch folder and set GTK_THEME, or screenshots mislead (they did here at first).

**Battery cost.** No timers and no polling. With nothing blocked, nothing wakes. The watcher sleeps in
`read()` on `/dev/kmsg`; it wakes at most 6 times a minute, and only while something is actually being
blocked; the notifier wakes only on an inotify event. Memory measured on this laptop: notifier 30 MB RSS
(14 MB its own, the rest shared GTK/GLib libraries), watcher about 11 MB. Rules are evaluated in the kernel
per new incoming connection only. Measured on this laptop only, not on the Chromebook.

**Tests.** `tests/test-firewall.sh` (in `run-all.sh`): settings validation, the rules text, then the
real rules in an unprivileged network namespace (`unshare -rn`) with two namespaces and a virtual cable:
public/private/allowed ports open or dropped, going out still works, reload over itself, off removes the
table; the helper's commands in test mode; kernel-log parsing, listener lookup and the 50-entry list; the
notification's words; the package's scripts. Interfaces in the namespace test are named `kt0`/`kt1`,
because `veth*` is always accepted.

**Not done / to check on the device:** installing the .deb on a real machine (pkexec prompt, the service
at boot, the dispatcher on a real Wi-Fi switch, the watcher reading /dev/kmsg as a hardened unit), Mica on
the real desktop, and the notification's buttons on KiteOS's notification server.

## Open to-do list

0. **Now (2026-12-12):** the 2.x line (branch `v2.x`) is where work goes on.
   Desktop 2.x details are in [DESKTOP2.md](DESKTOP2.md); the newest work is in
   the dated sections above, from "Quick settings Bluetooth list" on. The 1.x
   notes further down are history.
   - **Releases:** **v2.1.35** and **v2.1.36**, both 2026-12-12, are full
     releases with their .debs published, so `kite-update` offers them; their ISO
     builds were still running when this was written, and v2.1.34 stays Latest
     until v2.1.36's VM test is green (see "Releasing"; check `gh release list`).
     **v2.1.35** (small windows, the power button's two presses and hold, "Lock
     and switch the screen off", the lock screen drawn before sleep, faster Shut
     down and Restart from the login screen; kite-shell 2.1.27, plug-ins 0.5.28,
     kite-system 1.5.8, kite-storage 1.3.4, kite-phone 1.3.5; its first tag build
     failed on shellcheck, the tag now points at f9f2ecd) and **v2.1.36** (covered
     windows rest; kite-shell 2.1.28, plug-ins 0.5.29).
   - **The Fujitsu** (FARQ27011, i5-1145G7) is where 2.x changes are tried
     first; the repo is in `~/Project/kite-os` and Claude Code runs there. It is
     updated to **2.1.36** through `kite-update` (kite-shell 2.1.28, plug-ins
     0.5.29 from the release, kite-system 1.5.8, kite-storage 1.3.4, kite-phone
     1.3.5).
   - **Then on real hardware, what has only been tried in parts:** the lock
     screen across a real sleep and a real hibernate (no frozen desktop before
     the lock shows); Shut down and Restart from the login screen with a real
     shutdown; small windows at text sizes 1.25 and 1.5, and the Phone pages with
     a real phone; idle power with a covered window after the update (i915
     interrupts a second, PC10 in `pmc_core/package_cstate_show`, DC5/DC6 in
     `i915_dmc_info`).
   - **Tablet layout** (2026-12-13, merged to v2.x, not released; section above): the next release carries
     kite-shell 2.1.30 and plug-ins 0.5.30 (built on v2.x: build-compositor.yml run 49013596900, green). Still to try by hand: finger pulls and swipes, the keyboard coming off,
     Reduce motion, dark mode, the top-edge swipe over a full-screen app.
   - **Still open from before:** the Fujitsu's light sensor (`acpi-als`) reads
     0 lux; the **Lenovo Yoga Slim 7** has never run KiteOS (start with Secure
     Boot on, then face sign-in, 120 Hz in Battery saver, the woofers); the
     device checks in to-do 3 and 4.

   Earlier (1.x, kept as history): nothing was waiting to be released. **v1.6.0**
   (2026-12-02, tag on ee21a10) is the newest release: many computers
   (firmware for every maker and kite-drivers, Secure Boot, legacy BIOS),
   Balanced mode, the charge limit, screen scale, finger and face sign-in with
   the sign-in card, two graphics chips. Its tests and ISO build are green and
   the VM test of the release is fully green (run 46815681261, 0 failed
   checks: UEFI, Secure Boot CD and stick, legacy BIOS stick and install). It
   carries the ISO in two parts (GitHub's 2 GiB limit, see "Releasing"), the
   ISO's .sha256, kite-packages.sha256 and nine kite-*.deb files. (The first
   1.6.0 tag build failed on that limit; the release was deleted and made
   again on ee21a10. 56d5375 then fixed a boot-menu check that flaked under
   Secure Boot.)
   **Nothing in 1.6.0 has run on real hardware yet.** Try it on the
   Chromebook first. The stick's layout changed (it has a partition table
   now): write it again. On the installed system: `sudo kite-update`, then
   `dpkg --verify kite-system kite-desktop kite-storage kite-chromebook
   kite-docklike kite-screensaver kite-power-manager-plugins kite-howdy`
   (no output = exactly the released files; kite-howdy only where it is
   installed), then log out and in once (the 60 Hz switch and the sign-in
   card start at login). Then: the sign-in card with `sudo`; both power
   sliders with the touchpad, Balanced included; `sudo kite-power` on battery
   (does self refresh come on, any flicker, a blink when plugging in or out);
   the "Idle devices" line and the touchpad after a minute untouched;
   `kite-power sleep` after a 15-minute sleep on battery.
   Then the **Lenovo Yoga Slim 7** (never tried): starting with Secure Boot
   on (the lid only sleeps, and KiteOS says why), face sign-in with the
   infrared camera, the 120 Hz screen at 60 Hz in Battery saver, the woofers,
   Settings > Graphics and Settings > Drivers.
   After that, what is open: the device checks in to-do 3 and 4, the keyring
   at a new install's first login (gap described above), App Centre (to-do
   7) and the optional ideas (to-do 6). Desktop 2 (Wayland) is a separate
   line of work on the `v2.x` branch (docs/DESKTOP2.md there).
   Done since 2026-11-25: v1.5.0 to v1.6.0, each described above; the
   Chromebook is installed on the eMMC and is where changes are tried first
   (request → try on the device → owner's OK → commit, push, release → put
   the device back → `kite-update` → `dpkg --verify`).

1. ~~Push to GitHub and release v1.0~~: done 2026-11-23.
2. ~~Commit email~~: the owner kept the history as it is; new commits in this
   repository use the GitHub noreply address (repo-local `git config`).
3. **Real-hardware run, in progress.** Live USB on the device works: desktop,
   launcher, Brave, Wi-Fi, Bluetooth audio, animations, vivid colours, drive
   icons. **Installed on the eMMC and checked on 2026-11-25:** zswap, the
   memory guards, battery saving, vivid colours, keyd running, SOF card found,
   no failed services, and **hibernate and resume work** (`systemctl
   hibernate` from a live session: 1.27 GB image, 16 s to free memory first,
   session, Wi-Fi, Bluetooth, picom and vivid colours all back). Still to
   check from [INSTALL.md](INSTALL.md#after-installing-check-list): the lid's
   hibernate after 60 min (lid suspend works, also after a hibernate with
   kite-chromebook 1.0.2), keyboard top row, speakers and
   headphone jack, brightness keys. After installing, `kite-update` keeps
   it current.
4. **Brave hardware video decoding:** on by default from kite-desktop 1.1.0
   (after the v1.0 ISO): a KiteOS wrapper takes the place of
   `/usr/bin/brave-browser-stable` (dpkg diversion) and adds the flags in
   `/etc/kite/brave-flags.conf` (`--enable-features=AcceleratedVideoDecodeLinuxGL`).
   Still to do on the device: confirm `VaapiVideoDecoder` in
   `brave://media-internals`, measure CPU with and without, and try the
   commented-out `AcceleratedVideoDecodeLinuxZeroCopyGL`. YouTube may pick AV1,
   which the N4020 cannot decode in hardware: check the codec in "Stats for
   nerds" (`av01` = software decode) and, if so, look at blocking AV1.
5. ~~GitHub Actions workflow~~: works since 2026-11-23 (tests ~2 min, ISO
   ~13 min). See "Releasing" below.
6. Optional ideas, not started:
   - trim Papirus icon sizes (~10 MB, low value)
   - an "updates available" notification
   - a check that the keyd map matches the 11 G8 EE top row
7. **App Centre** (`kite-app-centre`): VM-tested in 1.3.1 (all four pages,
   Move a folder guard, disk setup). Still open: the `sudo -A` fallback with no
   polkit agent. (Search listing non-apps: done in 2.0.12, App Centre reads the
   AppStream catalogue; see DESKTOP2.md.)
8. **GitHub VM test** (`.github/workflows/vm-test.yml`,
   `tests/vm/ci-vm-test.sh`): KVM on the runner, a full live + install +
   installed-system run takes ~7 min (the install itself 161 s; 38 min in an
   emulated cloud VM). Since 2026-11-25 it runs on its own after the ISO build
   on every `v*` tag (the `vm-test` job in `build-iso.yml`); it can still be
   run by hand with `gh workflow run vm-test.yml -f tag=<tag>`. Since
   2026-12-01 a manual build (`gh workflow run build-iso.yml`, no tag, no
   release) is VM-tested too, on the ISO that run built (the `kiteos-iso`
   artifact): the way to try a change before releasing it. A failed check
   fails that job, not the release. It checks settings, not pixels, so a look
   at its screenshots is still needed. The boot-menu screenshot is the frame the
   OCR matched (GRUB boots after 5 s, so a fresh shot was black); `03-splash`
   usually shows the desktop already under KVM.
9. ~~Installer Summary cannot show the Desktop choice~~: the Desktop page is gone.
10. **Many computers, step 2: battery tuning per driver** (owner,
    2026-12-01). First part done the same day (kite-system 1.3.1,
    kite-desktop 1.4.10; container and noVNC rig only, no hardware):
    - **Charge limit** (`kite-power charge-limit on|off`, a switch in
      Settings > Battery shown only where offered): the kernel's
      `charge_control_end_threshold` (in Debian's 6.12 kernel: thinkpad_acpi,
      asus-wmi, dell-laptop, huawei-wmi, lg-laptop, msi-ec, toshiba_acpi,
      system76_acpi, fujitsu-laptop, cros_charge-control) gets 80 (or
      `CHARGE_LIMIT_PERCENT`), Lenovo's `conservation_mode` and Samsung's
      `battery_life_extender` get 1; Dell's `charge_types` is put on Custom
      and back. The choice is `/var/lib/kite/charge-limit`; `apply` sets it
      again at every start. Written straight to the kernel's files, not
      through TLP's battery plugins (three cases instead of sixteen, and TLP
      leaves thresholds alone while none are configured). Only the 80 was
      checked to be a value every one of those drivers accepts.
    - **Newer Intel graphics (xe driver):** the GPU cap also knows
      `card*/device/tile*/gt*/freq0/{rpn_freq,rp0_freq,max_freq}`, one cap
      per graphics engine. Debian's 6.12 still drives Meteor Lake (the
      Lenovo) with i915, so this is for Lunar Lake and later.
    - **AMD panel:** TLP 1.8 already lowers the backlight with adaptive
      contrast (`amdgpu/panel_power_savings`); 60-kite.conf sets level 3 on
      battery, 0 plugged in (power-profiles-daemon's power-saver value).
    - `kite-power` names the drivers (processor, graphics and whether a chip
      is asleep, Wi-Fi). Settings > Battery folds "what the modes do" away:
      with the new switch the window was taller than 768 px.
    - Looked at and left alone, with the reason: disks (TLP's defaults
      already save: SATA med_power_with_dipm, controller sleep, APM 128), a
      second graphics chip (nouveau and radeon switch themselves off; TLP
      keeps its hands off them), AMD processors (TLP's energy policy works on
      amd-pstate as on Intel), Wi-Fi beyond on/off (driver options such as
      iwlmvm's power_scheme are fixed when the driver loads, so they cannot
      follow the power mode without dropping the connection).
    - Still open: 60 Hz in Battery saver on fast screens (needs something in
      the session to hear about the mode without polling; neither of the
      owner's laptops has such a screen), thermald on Intel (a daemon: wants
      a measured reason), keyboard backlight, and every real-hardware check.
11. **Signing in with a finger or a face** (owner, 2026-12-01, in four
    one-line requests: face sign-in "like Windows Hello"; ticks for where
    biometrics are used and where the password; a setting for Howdy giving
    up too soon and a macOS-like notice; both "automatically there when
    install if the device support").
    - **`/usr/lib/kite/kite-signin METHOD PLACE on|off`** (root, pkexec,
      polkit `org.kiteos.signin`, always a password) is the only thing that
      edits PAM. Methods face, fingerprint; places login (`lightdm`), lock
      (`xfce4-screensaver`), admin (`sudo`, `sudo-i`, `polkit-1`). It keeps one
      marked block per file, just before the `common-auth` include, with an
      `auth sufficient` line per method (face first); removing the last one
      leaves the file as shipped. `polkit-1` lives in `/usr/lib/pam.d`, so it
      is copied to `/etc/pam.d` with a marker line and the copy is removed
      again. The methods' own all-or-nothing profiles are kept disabled
      (`pam-auth-update --disable`): Debian's fprintd profile is off by
      default, Howdy's is on by default and would cover every prompt.
      Proved on a real Debian 13 in the container: with fingerprint ticked
      for admin and no reader, `sudo` still takes the right password and
      refuses a wrong one, and unticking restores the files exactly.
    - **The notice** (`kite-auth-notice`, a `pam_exec` `optional` line before
      the method, admin places only): a desktop notification to the asker's
      session, "sudo in a terminal wants to check it is you / Look at the
      camera, or type your password." It returns at once and cannot fail a
      sign-in. At the lock and login screens the dialogs show the modules'
      own messages (Howdy's `detection_notice` is switched on).
    - **Settings > Fingerprint** (`kite-fingerprint-settings`): fprintd's own
      tools for adding and removing, three ticks through kite-signin.
    - **Settings > Face Sign-in** (`kite-face-settings`) and
      `/usr/lib/kite/kite-face` (polkit `org.kiteos.face`): `install` first
      looks for an infrared camera (v4l-utils is on the ISO: grey-only
      formats, or "IR" in the name) and stops at once without one; then it
      downloads Howdy 3.0.2's own .deb from its GitHub release (SHA-256
      fixed in the script, from the release's asset list), installs it
      without Recommends (howdy-gtk breaks sign-in where there is no
      DISPLAY, Howdy issue 1176), which makes Howdy's installer compile dlib
      19.24.9 with pip outside apt, fetches three models (28 MB), disables
      Howdy's profile again, and sets the camera, `detection_notice` and
      `no_confirmation`. Measured in a bare Debian 13 container: 231
      packages, 1,042 MB, 310 s; dlib builds against Python 3.13; `remove`
      takes all of it out again. `set scan-time= dark= strictness=` writes
      Howdy's `timeout`, `dark_threshold` and `certainty` (the window's
      "If it gives up too soon").
    - **At install:** Calamares step `shellprocess@kite-signin` runs
      `kite-face install` in the target after the initramfs step. No
      infrared camera: it ends at once, offline. With one and the internet:
      several minutes more and the 1 GB. Offline: it fails quietly and
      Settings can do it later. Fingerprint needs nothing (fprintd is on
      every install). Nothing is ever ticked by the installer.
    - **Unknown until tried on the Lenovo** (camera 04f2:b7f5, no report of
      it anywhere): whether the infrared light comes on under uvcvideo (a
      Yoga 9 of the same generation needed linux-enable-ir-emitter, which
      KiteOS deliberately does not run: firmware warning, a camera-wedge
      report), whether xfce4-screensaver's dialog (PAM as the user) and
      lightdm-gtk-greeter complete a face sign-in, whether polkit 126's
      sandbox lets a password prompt reach the camera, behaviour after
      sleep, how well it recognises, and whether the installer's chroot has
      working DNS for the download. A cleaner later step: build Howdy and
      dlib once when the ISO is made, so the installed system needs no
      compiler and no internet (about 1 GB less on disk).
12. **First ISO with step 1:** build it on GitHub (`gh workflow run
    build-iso.yml`, or a tag), read the VM test (boot through the shim,
    firmware trim, peripherals hook), then try the stick on the Lenovo with
    Secure Boot on (live session only: Windows stays) and on the Chromebook.
13. **KiteOS Phone: smoother app windows** (owner, 2026-12-11, written on the
   Mac; continue on the Fujitsu). The macOS edition (kite-phone-mac v1.0.0)
   streams visibly smoother with the same phone: it decodes on the GPU, while
   KiteOS's stock scrcpy decodes in software on the CPU. The plan, in order:
   measure (`top`, `intel_gpu_top`, `vainfo`, the fps figure), GPU renderer
   and codec by laptop, laptop Wi-Fi power save off while streaming, the Mac's
   scroll tuning, then KiteOS Phone's own client decoding with VA-API
   (GStreamer). Everything is in [phone/SMOOTHER-STREAMING.md](phone/SMOOTHER-STREAMING.md).
   **2026-12-11 on the Fujitsu (committed, not released):** measured (the
   link, not decoding, is what stutters; 5 GHz is the big gain), the video
   buffer now follows five minutes of pings (next windows only, at most
   250 ms), Battery saver 30 fps, fewer pixels tried and taken back, and the
   touchpad glide in phone windows (plug-ins 0.5.23: finger pace ×2.5, one
   axis, a glide only after a hard flick, 2200 points a second, 50 %, 500 ms;
   tuned by the owner with sliders). Needs a release:
   build-compositor.yml first, then kite-phone and the plug-ins. Next: port
   the glide's values to the Windows edition (SMOOTHER-STREAMING §3).
   **§4 built the same day:** `kite-phone-window`, KiteOS Phone's own window
   decoding on the graphics chip (GStreamer VA-API into the GTK window), used
   wherever `--check` says it can, scrcpy elsewhere; tried on the Fujitsu
   with the owner (picture, title bar, touch, typing, Back, fit, resize, the
   phone's screen), preferred over scrcpy side by side. Try it on the
   Chromebook before the release.
14b. **Mapped keys built 2026-12-11** in the own window (to-do 14, way A):
   presets, Ctrl+Alt+K, the title bar's keyboard button (plug-ins 0.5.24)
   and the editor over the live picture; tried with the owner in YouTube.
   Details in [phone/KEY-MAPPER.md](phone/KEY-MAPPER.md). Also the same day:
   Settings > Mouse and touchpad > Scrolling speed (Wayfire's
   touchpad_scroll_speed; the owner uses 0.6), and phone windows divide that
   speed back out (kite-phone-keys), so their tuned pace stays.
14c. **Black phone windows on idle (found 2026-12-11 on a HOT 60 Pro+):** on
   Android 14+ each app display has its own sleep timer at the phone's screen
   timeout (30 s there); X's display switched off and its window went black
   for good (shell-injected input and KEYCODE_WAKEUP do not wake that display
   group). The agent now holds the phone's screen timeout at its longest
   while any window is open and puts the phone's own value back after the
   last one (kept in ~/.local/state/kite/phone/<phone>/screen-timeout, so a
   crash or a dropped link restores it when the phone next connects).
14. **KiteOS Phone: mapped keys** (owner, 2026-12-11, written on the Mac;
   continue on the Fujitsu). Port the macOS edition's key mapper: keys play
   taps, swipes, holds, a W/A/S/D joystick and recorded macros, per app, with
   TikTok/Instagram/YouTube presets, an editor over the window and a toggle.
   Same JSON keymaps as the Mac. Plays through KiteOS Phone's own client if
   to-do 13 builds one, else a virtual wlr_touch in kite-phone-keys. Plan in
   [phone/KEY-MAPPER.md](phone/KEY-MAPPER.md); nothing built yet.

## How it was built and tested (so you can repeat it)

The cloud sandbox could not reach Debian mirrors directly, so it used a local
HTTP relay (`KITE_MIRROR`, `KITE_SECURITY_MIRROR`, `KITE_BRAVE_MIRROR`,
`KITE_ONLYOFFICE_MIRROR` variables) and `KITE_NATIVE=1` in a Debian 13 chroot.
**On a normal machine none of that is needed:**

```bash
sudo ./build.sh                       # uses Docker/Podman + debian:trixie, ~15–30 min
```

VM testing uses `tests/vm/kitevm.py` (QEMU + OVMF; uses KVM automatically when
`/dev/kvm` is writable, which makes it ~10–30× faster than the sandbox's
emulation). Needs `qemu-system-x86 ovmf imagemagick tesseract-ocr`.

```bash
qemu-img create -f qcow2 emmc.qcow2 32G
KITEVM_RES=1360x768 tests/vm/kitevm.py start live --iso out/kiteos-*.iso --disk emmc.qcow2
tests/vm/kitevm.py shot live screen.png
tests/vm/install-flow.sh live                         # KITE_INSTALL_X/Y move the taskbar click
tests/vm/kitevm.py start inst --disk emmc.qcow2       # boot the installed system
tests/vm/kitevm.py usb inst add usb.img               # hot-plug a USB disk image
```

Use `KITEVM_RES=1360x768`: QEMU's VGA cannot do 1366×768.

RAM/CPU of the apps was measured by running the unpacked image's own session
natively (`tests/measure/chroot-session.sh` + `measure-procs.py`, pinned to 2
cores). On the device, use `sudo kite-resource-report`.

### Gotchas learned the hard way

- **`set -o pipefail` + `grep -q`** makes the left side fail with SIGPIPE.
  Use `grep … >/dev/null` or `awk`. This broke `build-extra-debs` and `swap_active`.
- **`apt-get --assume-no` exits 1** even when it only reports the size. This
  silently broke `kite-storage install`; it's now wrapped with `|| true`.
- **`dpkg-query -S` once per file is very slow** on a slow CPU (over a minute
  for the app list). Pass all files to one call.
- **Calamares `grubcfg` strips `resume=`** from `/etc/default/grub`, so
  hibernation params live in `/etc/default/grub.d/kite-resume.cfg`.
- **Calamares slideshow** needs `qml6-module-qtquick` **and**
  `qml6-module-qtquick-window`. They are Recommends, so they're not installed with
  `--apt-recommends false`. Both are removed after install via `packages.conf`.
- **Calamares password page** needs `dictcheck=0` (no cracklib dictionary).
- **live-build "optional packages" hook with `first_of`** let apt pick a heavy
  polkit agent (ukui-polkit plus GIS/OpenCV/MySQL). List packages explicitly instead.
- **xfce4-panel `force-all-internal` crashes the panel.** It saves ~200 MB (no
  wrapper process per plugin), but `xfce4-power-manager-plugins` 4.20 and
  `xfce4-pulseaudio-plugin` 0.4.9 both register a GObject type called
  `ScaleMenuItem`. In one process, opening the battery menu and then the volume
  menu (or the other way round) crashes the panel, and the session restarts it
  (`cannot register existing type 'ScaleMenuItem'` in `~/.xsession-errors`).
  Off since kite-desktop 1.2.4.
- **ONLYOFFICE needs `libxcb-shape0`** but does not depend on it. Without it,
  `DesktopEditors` exits at once (`libxcb-shape.so.0: cannot open shared object
  file`). The "crashes under QEMU" note from earlier VM runs may be this too.
- **xfwm4 shadows:** `show_popup_shadow` covers only override-redirect windows
  (GTK menus). The Whisker menu and the clock calendar are ordinary managed
  windows, so they follow `show_frame_shadow`, the same setting as app
  windows (xfwm4 4.20 `compositor.c`). The owner chose to keep window shadows.
- **nm-applet started before the tray** shows two icons. It starts through
  `/usr/lib/kite/desktop/after-tray`, which waits for `org.kde.StatusNotifierWatcher`.
- **Tray icons:** GTK only recolours *fills* of symbolic SVGs (why the old
  KiteOS tray icons were drawn as filled shapes). The systray requests
  `<name>-symbolic` at a forced size. Panel/tray icon sizes: 24/20
  (`xfce4-panel.xml`).
- **Brave's launcher reads no flags file** (`/opt/brave.com/brave/brave-browser`
  just runs `brave "$@"`); `~/.config/brave-flags.conf` is an Arch packaging
  convention. Hence the diversion and wrapper in kite-desktop. Chromium keeps
  only the last `--enable-features`, so the wrapper merges them.
- **`xrandr --set CTM` takes nine decimal matrix values** (`1,0,0,0,1,0,0,0,1`) on
  Debian 13: xrandr's `ctm_from_string` encodes them to S31.32 itself. The
  18 pre-encoded integers older guides show are read as coefficients in the
  hundreds of millions and turn the screen white (shipped by mistake in v1.2,
  fixed in kite-desktop 1.1.2). The 11 G8 EE does apply CTM in hardware.
- **Brave rotated its apt signing key.** The new release key
  `DBF1A116C220B8C7164F98230686B78420038257` was verified against
  brave.com/signing-keys.
- **VM quirks, not product bugs:**
  - The screen stays black after DPMS blanking under QEMU VGA (`xrefresh` fixes it).
  - OVMF only boots devices that have a `bootindex`.
  - The installed system uses the UK layout, so typed `|` and `@` come out wrong unless you `setxkbmap us`.

## Key design decisions

| Decision | Why |
|---|---|
| XFCE (not GNOME/Plasma), windows layout from docker-crd-vstunnel | RAM: idle system 640 MiB total. 1.3 replaced the ChromeOS-style shelf + rofi launcher with the container's two layouts (owner's call, 2026-11-23); the mac one was dropped on 2026-11-24 (owner's call: focus on windows) |
| One layout, applied by `kite-layout` | Layout files live in `/usr/share/kite/layouts/{common,windows}` and are applied to an account at first login (`kite-user-init` → `kite-layout --first-login`), not via `/etc/skel`; `kite-layout windows` puts them back |
| Standard Papirus-Light icons, tray included (since 2026-11-24, owner's call) | Until then the KiteOS-Tray-* packs over the `KiteOS` pack over the layout icon theme (copied from docker-crd-vstunnel, plus NetworkManager glyphs and a drive-icon fix); all removed. The Start and Search glyphs live on as `kite-start-symbolic` / `kite-search-symbolic` in hicolor |
| Fluent via a live-build hook from a pinned release tag | Not in Debian; same tags as the container. Only new ISOs update them, not `kite-update`. Not checksum-pinned yet |
| Swap **file** sized RAM + min(RAM/2, 4 GiB), ext4 only | Hibernation must work. RAM + 1 GB (until kite-system 1.2.2) left too little room on the device once ~2 GB was already swapped out; the owner set the new rule. Calamares' "suspend" swap sizing caps at 10 % of the disk; btrfs swap files are fragile |
| zswap (zstd), not zram | zram can't hold a hibernation image |
| suspend-then-hibernate enabled **only after** resume is configured | A half-configured system must never make the lid do nothing |
| `kite-storage`: move whole package-private dirs and symlink them | dpkg follows directory symlinks on upgrade. APT `Pre-Install-Pkgs` hook refuses to touch apps whose disk is unplugged |
| Fluent-Light theme, Papirus-Light icons; Orchis and the Papirus-inheriting KiteOS icon theme were the 1.2 shelf's | Orchis-Light-Compact is still the fallback when Fluent is missing |
| xfwm4 + picom for animations (2026-11-25, owner's call), not Compiz | Keeps xfwm4's Fluent theme, window keys and settings as they are; picom only composites. Calm animations (short, small zoom, none on resize). xfwm4's compositor is the fallback. Compiz was built and tried first, then dropped by the owner |
| Brave policy: Rewards/Wallet/VPN/Tor/P3A off | Lighter; owner can change `/etc/brave/policies/managed/kite.json` |

## Tray arrow with no tray icons (2026-12-14, released in 2.3.2: kite-shell 2.1.38)

Owner's screenshot: the tray's "Show hidden icons" chevron showed with no tray icon registered and opened
an empty card. `Tray.__init__` called `self.more.show_all()` and only `relayout()` (run when an item comes
or goes) hid it, so with no items ever it stayed. Now only the chevron image is shown at start; `relayout`
alone decides the button. Checked on a private session bus (old code: chevron at 0 icons; new: only at 4+)
and live on the Chromebook after installing 2.1.38 and restarting the shell. Battery: no change.

## Separate taskbar and dock hide (2026-12-14, released in 2.3.3: kite-shell 2.1.39)

Owner: "separate taskbar and dock hide setting". New shell.ini key `kite-shell dock_autohide` (same values as
`taskbar_autohide`); `autohide.mode()` reads it while the bar is the dock (`autohide.set_docked`, called by
`panel.set_dock`, which then re-applies auto-hide), and falls back to `taskbar_autohide` while it is unset or
empty, so updated machines behave as before. Settings > Appearance: "Hide the taskbar" and "Hide the dock"
drop-downs; Reset the desktop clears `dock_autohide`. Checked: tablet-layout and auto-hide tests by hand
(sandboxed HOME), the Settings rows on screen, and live on the Fujitsu after installing 2.1.39 and restarting
the shell (dock_autohide=true left the taskbar on its own choice, no traceback). **Not exercised live:** the
dock hiding with a different choice from the taskbar in the tablet layout. Battery: no change (same shell.ini
watch).

## Layout tile: Desktop, Tablet or Auto (2026-12-14, released in 2.3.4: kite-shell 2.1.40)

Owner: "3 switch toggle to layout in quick setting: Desktop, Tablet and auto ... desktop and tablet: stay on the
layout whatever ... auto: auto detect, like now", then "like light/dark mode". The Tablet layout tile is now
**Layout**, built as the Dark mode tile: named after the choice (Desktop / Tablet / Auto layout, new symbolic
icons `kite-layout-desktop|tablet|auto` from artwork/icons/kite-icons.py), on while the tablet layout is in force;
a click switches to the other layout (kept as a fixed choice), its › opens `LayoutPage` with the three. The
choice is the new shell.ini key `kite-shell layout` (`auto` when missing or unknown), read on the first
`tabletlayout.active()` and followed through the shell's one shell.ini watch; Reset the desktop clears it. The
old "the tile holds until tablet mode next changes" override is gone: Auto is that behaviour, Desktop and Tablet
ignore tablet mode. Updated machines start on Auto, as before, so no migration. Picking a layout that changes
what is in force closes Quick settings (panel.apply_layout closes pop-ups, as the old tile did). Checked: layout
tests with a sandboxed HOME (no pytest here); icons rendered; owner installed 2.1.40 on the Chromebook: "works".
Battery: no change (no timer, same watch).

## Managed sleep for the phone (2026-12-14, not released: kite-phone 1.3.6, companion 1.0.42)

Owner's decision, Windows first (KiteOS Phone for Windows a7f7a58, 1.1.2), then ported here: while the computer is
connected the phone looks and behaves as usual (its own screen timeout, the power button, locked) but never really
sleeps, because a sleeping phone blacks out the scrcpy displays behind the app windows. The companion 1.0.41's (1.0.42 pinned)
`ScreenBridge` (run as adb's shell from its APK, like ClipBridge) turns every sleep Android takes into "locked,
awake, panel off". Here (`kitephone/extras.py`, managed sleep section): one idle `adb shell -T` per phone with
`companion.SCREEN_COMMAND`, started by `link()` (the companion's service is on) and only with `companion_ok`
(MIN_VERSION 42); READY → `DARK` (unless the phone-screen window is open); the bridge's DARK/LIGHT renew CONNECTED
at once with the new extras `managed_sleep true` (always) and `dark` (the companion holds the screen only while
dark; no KiteOS lock in managed mode). Let go (Disconnect, Forget, Phone off, agent stop, phone gone): `END`
written at once, the process stopped 1.5 s later; a connection that moves (Wi-Fi ↔ cable) only swaps the bridge.
A bridge that ends by itself forgets "dark" and starts again after 30 s. The phone-screen window closing says
DARK; a protected video handed to the phone says LIGHT, DARK when it comes back or its window closes. While a
bridge runs, windows no longer ask scrcpy for `--turn-screen-off` (scrcpy turns the panel on when it ends).
`scripts/phone-tools.conf` pins companion 1.0.42. Tests: `test_phone_core.test_managed_sleep_words`,
`test_phone_extras.test_managed_sleep_*` and `test_no_screen_off_from_windows_while_managed`, written on the
Windows laptop without pytest, **not run yet**: run `tests/run-all.sh` before committing. Not tried on a phone
from KiteOS. Screen timeout (owner, 2026-12-14: "let ScreenBridge time out"): the 2026-12-11 hold of the phone's
screen timeout at "never" is now only for a phone that is not managed (setup unfinished); a managed phone keeps
its own timeout, and companion 1.0.42's ScreenBridge tells Android every 10 s that app displays in a power group
of their own are in use (IPowerManager.userActivity(displayId, ...), allowed for adb's shell; group-0 displays
are never told, or the phone would stay lit). A timeout held before the bridge was ready is put back on READY.
Checked on the Android 17 emulator only, which puts app displays in group 0: the call works from the shell; the
Infinix's own groups need the real phone. Battery: one more idle `adb shell` per connected phone (no
polling here; ScreenBridge waits on Android's display listener); on the phone, an awake phone with its panel off
instead of real sleep while connected.

## Menus: round at the bottom too (2026-12-15, kite-shell 2.1.41, not released)

Owner: "sometimes the bottom of popup menu not rounded like top one, it makes the menu look like cut in half".
Two causes, both reproduced on the Fujitsu with a GTK 3 test menu and grim (scale 1.25):
- `gtk-apps.css` sets `decoration { border-radius: 8px 8px 0 0; }` for windows. It is loaded from the account's
  gtk.css at GTK's **user** priority, above the theme and above the shell's own sheets (application priority), so
  it also squared the bottom of every menu's pop-up window: the outline and shadow under the round menu card were
  square. The shell's `window.kite-menu-window decoration { border-radius: 8px }` never won. Fix: a later
  `window.popup decoration { border-radius: 8px; }` in gtk-apps.css (all GTK 3 menus, combo lists, the shell's).
  Menu scroll arrows also take the menu's background and 7 px corners (the theme drew them as square white
  strips), so a menu taller than its room keeps round ends.
- A tray icon's menu (dbusmenu) opened on its first entries; on Wayland GTK 3 cannot grow an open pop-up
  (`reposition()` and a second `popup_at_*` do nothing), so the rest arrived into a short menu cut off by a scroll
  arrow. `tray.py` now opens it when a 50 ms look finds no new entry (at most the old second), and when the program
  changes the entries of an open menu (its about-to-show) and the height no longer fits, closes it and opens it
  again 80 ms later (opening again in the same tick fails), at most twice per opening.
Not changed then: menus opened low in a window ran over the taskbar (fixed next, below). GTK 3 pop-overs were not
looked at on the screen. Checked: tests/shell/test_menu_corners.py (7) with a sandboxed HOME (no pytest here); the CSS by
screenshots before/after; the tray change only by the unit tests and the test menu (no sudo to install it live).
Battery: none (the 50 ms look already ran while a menu was asked for; nothing new runs while idle).

## Menus stay out of the taskbar (2026-12-15, kite-wayfire-plugins 0.5.33, not released)

Owner: "fix the menus that slide over the taskbar too". Wayfire 0.9 keeps an xdg pop-up inside
`output->get_relative_geometry()` (the whole screen; src/view/xdg-shell.cpp `unconstrain()`), so a menu opened low
in a window, which fits the screen but not the room above the taskbar, opened down over the taskbar. With the pointer
inside the window Wayfire does flip a menu that would leave the screen (measured with a GTK test menu; an earlier
test that seemed to show sliding had its anchor below the window). Apps cannot fix it: a GTK 3 window on Wayland does
not know where it is on screen (the desktop can, and turns its menus itself, desktop.py popup).
`kite-place` now fits every new pop-up of a window again into the **work area** (`wlr_xdg_popup_unconstrain_from_box`,
the app's own flip/slide/resize rules), measured as Wayfire does (box minus the window surface's `to_global`), maths
in `src/kite-popup-box.hpp` with `tests/popup-box.cpp`. Timing: Debian's Wayfire (patch 0013, wlroots 0.18 port)
sends `new_xdg_surface_signal` only for windows, just before it makes the window's view, so kite-place's listener on
the surface's `new_popup` runs before Wayfire's; a pop-up's own surface is watched from its parent's `new_popup` (for
submenus). That listener only queues the pop-up and adds an idle, which runs after Wayfire's unconstrain and before
the configure idle it scheduled, so the first configure already carries the fitted place. Left alone: full-screen
windows, pop-ups of layer-shell surfaces (the shell's own), pop-ups already mapped (windows opened before the plug-in
loaded). Needs a sign-out after installing (Wayfire keeps the old .so). Checked: header test logic by reading (no
compiler here); compile and meson tests by build-compositor.yml. Battery: one idle per new pop-up, nothing while idle.

## Files > Properties like Windows (2026-12-15, kite-shell 2.1.43, KiteOS 2.3.11 notes, not released)

Owner: "make it more like windows with many can be change, learn windows files/explorer for that". Grill answers:
tabs General + Security + Details, and both extras (Shortcut, Customise); owner change WITH the administrator's
password; music tags editable (new dependency python3-mutagen). The old read-only card in dialogs.py is gone.
- `kitefiles/properties.py`: tabbed dialog (kiteui.pill_group over a homogeneous Gtk.Stack, pages scroll past 500 px),
  OK / Cancel / Apply in Windows' order; facts on one line each (`InfoCard`: label left, value right, one SizeGroup per
  page). Tabs: one item = General, Security, then Details (file) or Customise (folder); a link or a .desktop launcher
  also gets Shortcut and opens on it (Windows' order and first tab); several items = General only (as Windows).
  Nothing changes until Apply/OK; Apply runs a `Plan` off the main loop (user steps, then one `pkexec` batch, then the
  rename last), shows failures in one message, then rebuilds the dialog from the new state. Trash, network places and
  /proc are shown without Apply.
- General: name box renames (Files' window passes `renamed=`, so Ctrl+Z undoes it like F2; the `.hidden` entry follows
  the new name), Opens with + Change… (`dialogs.choose_default_app`, the Open with chooser refactored into
  `_choose_app`; takes effect at once, as on Windows), Size / Size on disk (st_blocks, hard links once) / Contains,
  Created (GIO time::created = statx btime) / Modified / Accessed, Read-only and Hidden ticks (tri-state for several;
  clicking a dash ticks all). Read-only = no write bits for anyone, untick = owner write back; for a folder a pill asks
  "This folder only / And everything inside". Hidden = the folder's `.hidden` list (GIO and every GTK file manager read
  it); dot names stay hidden (tick greyed).
- Security: owner (people uid 1000-59999 + root) and group drop-downs, access per class (files None / Read only /
  Read and write; folders None / List files only / Open files / Create and delete files; odd bits show as Special and
  are kept), Allow running as a program, Apply to everything inside (folders same levels, files the matching read or
  read-write, run bits kept; "None" clears a class's run bit too). Done as you when the item is yours and the group is
  one of yours; otherwise one `pkexec /usr/lib/kite/kite-file-access` (JSON changes on stdin: owner, mode, inside,
  readonly; lchown, links never followed; policy `org.kiteos.file-access`, auth_admin every time). A recursive walk
  opens a folder (u+rx) before going in and closes it after, so taking access away never locks the walk out.
- Details (`kitefiles/mediainfo.py`, worker thread): pictures GdkPixbuf.get_file_info + Preview's EXIF reader
  (`kiteapps/preview.read_exif/describe_exif`); music/video GstPbutils.Discoverer (tags, length, streams); PDF Poppler;
  a File section at the foot. Music tags (title, artists, album artist, album, year, #, genre) are editable when
  mutagen reads the file (easy tags; "A; B" splits artists and genres); kite-shell now Depends on python3-mutagen.
- Shortcut: a link's target (retargeted in one step: new link renamed over the old), Open file location (Files'
  window goes there with it selected; standalone, `kite-files TARGET`); a launcher's Name / Comment (locale key kept
  when there is one) / Exec / Path / Terminal / Icon written with GLib.KeyFile (comments and translations kept).
- Customise: folder icon via GIO metadata `metadata::custom-icon` (a picture's URI) or `metadata::custom-icon-name`
  (a theme icon), as Nautilus/Nemo keep it (gvfs-metadata, per user; a move outside GIO loses it). Picker = the
  theme's Places icons, one of each picture (content hash: KiteOS ships copies), or Choose a picture…. Shown by the
  Files view (`view.ATTRS` + `kiteui.custom_folder_icon`, not on /proc) and the desktop (`desktop._custom_icon`).
- Tests: `tests/shell/test_files_properties.py` (24, run here with a sandboxed stand-in runner; the mutagen round trip
  and the root helper run only where mutagen / root exist), `test_dialog_corners.py` now reads properties.py. A
  scripted run drove every Apply path on scratch files (rename + Hidden + Read-only, access + running, folder icon
  set and reset, link target, launcher fields, several items, everything inside, owner change batched for the helper,
  a bad name keeping Apply grey): all passed. Screenshots of every tab checked (folder, picture, song, PDF, link,
  launcher, several items, icon picker).
- Not exercised: the pkexec password path on a real install (the helper ran only its refuse-without-root path here),
  writing music tags (mutagen not installed on this laptop), the dark theme, kite-apphost's Files.
- Battery: none while idle; the work runs only while Properties is open (one tree walk, one media probe). The Files
  view asks GIO for two metadata attributes more per item (read from gvfs-metadata's memory-mapped store).

## Releasing

Push a `v*` tag and the Build ISO workflow (`.github/workflows/build-iso.yml`)
runs the tests, then two jobs side by side (owner, 2026-12-07: installed
computers should not wait for the ISO):

- **debs → publish-debs** builds the KiteOS packages
  (`scripts/build-debs.sh`), puts them and `kite-packages.sha256` on the
  release, and makes it a full release. `kite-update` never offers a
  pre-release, so installed computers get the update from that moment, while
  the ISO is still building (about 15 minutes after the tag instead of an
  hour).
- **iso** builds the ISO and attaches only `kiteos-<version>-amd64.iso` (in
  parts, see below) and its `.sha256`; the packages on the release stay the
  ones publish-debs put there.

Then **vm-test** boots, installs and checks the release's ISO, and **latest**
marks the release Latest when it passed (never a v1.* one). The trade-off:
the packages reach installed computers before the VM test has checked a fresh
installation; the tests job still gates both.

**From 2026-12-21 (owner):** work happens on `main` (v2.x merged into it, no longer used), and releases
are numbered `vYYYY.M.N` (year, month, increment: `v2026.12.1`, `v2026.12.2`, `v2027.1.1`); package
versions are unchanged. 2.x computers follow these tags (`kite-update`, FOLLOW_MAJOR None, tags compared as
numbers). In the commands below read `v2026.12.1` for `v2.1.2`.

Create the release with its notes right after pushing the tag, as a
pre-release (publish-debs makes it full):

```bash
git tag v2.1.2 && git push origin v2.1.2
gh release create v2.1.2 --verify-tag --prerelease --latest=false --title "KiteOS 2.1.2" --notes-file docs/release-notes/2.1.2.md
```

Since 2.0 the notes are kept in the repository first, one file per release:
`docs/release-notes/<version>.md` ("KiteOS <version>: summary", then New /
Changed / Improved / Fixed / Updating), passed as `--notes-file`.

GitHub takes release files up to 2 GiB. Since 1.6.0 (2.37 GB, firmware for
every maker and face sign-in) the ISO is bigger, so the workflow uploads it in
parts of 1900 MiB (`kiteos-<version>-amd64.iso.part00`, `.part01`, ...); the
`.sha256` is still the whole ISO's. Joining after download:

```bash
cat kiteos-1.6.0-amd64.iso.part* > kiteos-1.6.0-amd64.iso      # Linux, macOS
cmd /c copy /b kiteos-1.6.0-amd64.iso.part00 + kiteos-1.6.0-amd64.iso.part01 kiteos-1.6.0-amd64.iso   # Windows
```

The VM test joins them itself before it boots the ISO. A smaller ISO goes up
whole, as before.

**Prove the tests before tagging** (2026-12-13, after the 2.3.0 tag had to move twice): CI runs the tests
as root, with shellcheck, python3-yaml and pytest, none of which the Chromebook has, so a local run is not
enough. Push to the branch, run `gh workflow run build-iso.yml --ref v2.x`, wait for its `test` job, cancel
the rest of that run, then tag. Tests that use a program's test mode must run it as `nobody` under root.

Every release also carries the `kite-*.deb` files and
`kite-packages.sha256`, which `kite-update` on installed systems uses. So a
fix that needs a new Debian package must add it to a kite package's
`Depends` (as `libspa-0.2-bluetooth` is), not only to
`live/config/package-lists`, or installed systems won't get it.

"Latest" (owner, 2026-12-03): from v2.0.2 the newest 2.x release is marked
latest, by the workflow's latest job once the VM test passed, and a v1.*
release never is.

Without a release, a pushed tag gets one with generated notes. Manual runs
(`gh workflow run build-iso.yml`) build both and leave the ISO and the
packages as 90-day artifacts (`kiteos-iso`, `kite-debs`); nothing goes on a
release.

## Continuing on another machine

Everything needed is in this repository and on GitHub; nothing lives only on
one laptop.

```bash
gh auth login                      # GitHub.com, SSH or HTTPS, browser login
gh repo clone iwankurnia/kite-os && cd kite-os
git config user.name "Iwan Kurnia"
git config user.email "6760806+iwankurnia@users.noreply.github.com"   # repo only, keeps the work address off new commits
claude                             # reads CLAUDE.md, which points here
```

Where things stand (2026-12-12): work goes on in branch `v2.x`; the newest
releases and what to check next are in to-do 0. 2.x changes are tried first on
the Fujitsu FARQ27011, where Claude Code runs (`~/Project/kite-os`), and kept
current with `kite-update`. The Windows laptop has a clone in
`Code\Personal\kite-os`, the Mac in `~/Project/Personal/kite-os`. Next: to-do 0.

To pick up in Claude Code on the other laptop, start a **fresh** session in the
cloned folder (not a moved one) and say: "Read CLAUDE.md and docs/HANDOFF.md,
then continue with the open to-do list". On the Windows laptop the clone goes
in `Code\Personal\kite-os`; first time there, run the clone and git config
lines above. The skills repo's memory (`notes/memory/project-kiteos.md`) has
the same pointers.

- Builds: no local build needed. Push a tag or use
  `gh workflow run build-iso.yml` (see "Releasing"); `gh run download <run-id> -n kiteos-iso`
  fetches a manual run's ISO.
- Flashing: on macOS, `diskutil list external` then `sudo dd if=<iso> of=/dev/rdiskN bs=4m`;
  on Windows use Rufus in DD mode (or balenaEtcher). Check that the disk is the
  USB stick first; it is erased.
- Local test runs need Linux as root (`sudo tests/run-all.sh`); on macOS or
  Windows, rely on the workflow's test job.

## Double tap to wake (2026-12-14, KiteOS 2.3.6: kite-phone 1.3.7 (released as 1.3.8), companion 1.0.43)

Companion 1.0.43's ScreenBridge watches the touchscreen with `getevent -lt` only while the panel is held dark
(managed sleep) and lights it on two short taps (<= 300 ms each, 40-350 ms apart, within a fifth of the width), as
the power button does. kite-phone only pins the APK (`scripts/phone-tools.conf`) and needs it (`companion.MIN_VERSION`
43); no agent change. Tried on the emulator (console `event send`); battery: a blocked read while dark, nothing while lit.

## Restart the phone link on the front page (2026-12-15, KiteOS 2.3.6: kite-phone 1.3.8)

Owner: move Restart the phone link from Phone settings > Connection to the Phone app's front page. It is now a flat
pill with view-refresh-symbolic at the foot of the phone column, above Phone settings (`foot` box); the old row's
words are its tooltip; while busy its label (`restart_label`) reads "Restarting the phone link...". Same
`RESTART_COMMAND`, no battery cost. Installed and tried by the owner on the Chromebook (1.3.8 from a local build).
Applied the same day to KiteOS Phone for Windows and for macOS (see their repos' release notes).

## Phone Files tab: microSD card, copy progress, menu hover (2026-12-15, KiteOS 2.3.7: kite-phone 1.3.9)

Owner, three asks in one sitting. (1) The Files tab reads the phone's public volumes once on opening and on rescan
(`sm list-volumes public`; block major 179 = SD card, else USB drive; `library.parse_volumes`, `Library.volumes`); a
line under the title (`crumbs`) holds a flat pill naming the storage (phone-symbolic / media-flash-symbolic) whose
menu switches storage, and the path as "› DCIM › 100IMAGE" (he asked for it under the title: beside it the path was
squeezed to "..."). `library.kept_path` keeps every storage root and its Android folder from Delete. (2)
`Page.copy_progress(verb, n)` shows a bar at the page's foot for copies of two or more files (Photos save/send/drag,
Files send/drag), counting files as each ends; `each_with` steps sequential loops, `DragOut(step=)` the parallel
drag copies. (3) `menu_button` clears PRELIGHT|ACTIVE on the menu's hide (the open menu held the pointer, so the
button never saw it leave), as the tray's `on_menu_hidden`. Checked on the Chromebook against his SH-M33 with a
card (/storage/6AB8-DE0D): a scripted copy of the app (APP_ID swapped, grim shots) browsed the card, sent 15 x 3 MB
with the bar counting, deleted the test folder. Battery: one adb call per tab open/rescan, nothing while idle. The
"negative dimensions" GTK warnings (KitePhoneLean) predate this. Windows 1.1.6 and macOS 1.0.4 carry the same.

## Dialogs: no notches under the title bar (2026-12-15, kite-shell 2.1.42 + kite-storage 1.3.6, not released)

Owner (screenshot of Files > Properties): black corners where the dialog's title bar met its body; "check every
pop-up like this and fix". Cause: GTK 3 paints a window's body **below** its title bar with the window's own
border-radius. `gtk-apps.css` (every GTK 3 app, user priority) and `kite-ui.css` set `dialog.csd { border-radius:
8px }`, so every dialog that keeps a title bar had its body rounded at the top as well; the corners under the bar
showed what was behind, black where the opaque region claims them. Message dialogs too: GTK always gives them an
empty title strip, which `kiteui.dialog_look` keeps. Reproduced with grim over a red parent window (the notches
show red), on this laptop.
- Fix (both sheets): `dialog.csd, messagedialog.csd { border-radius: 0 0 8px 8px }`, `dialog decoration` stays
  8 px, and only `dialog.csd.kite-dialog` (dialog_look: an empty 0 px strip, no bar) is round all round. Covers
  file choosers, colour/app pickers, Settings' header-bar dialogs, App Centre and any non-KiteOS GTK 3 app.
- Files > Properties now calls `kiteui.dialog_look` (title = the name line), as DriveProperties already did.
- App Centre (kite-storage) never used the dialog pattern: a `dialog_look(d)` helper applies kiteui's when
  kite-shell is there (plain GTK otherwise) to its five app dialogs; the sudo askpass box is left as it was.
- The desktop's own tell/ask message boxes (kiteshell/desktop.py) load neither sheet's dialog rule; left as they were.
- Tests: `tests/shell/test_dialog_corners.py` (run here by hand: no pytest on this laptop). Battery: none (CSS only).
- Checked on screen: plain dialog, dialog_look dialog, message dialog, the real Files Properties (repo code and
  sheets loaded over the installed ones). Not yet checked: the dark theme and a real install of the debs.

## Files: Sort and View menus as Windows 11's (2026-12-15, RELEASED in KiteOS 2.3.12: kite-shell 2.1.44)

Owner (screenshot of the command row): "make this two menu popup more nice and more complete like windows".
- **Look:** every row has its picture (new symbolic icons `kite-files-*` in artwork/icons/kite-icons.py, drawn in
  the theme's 16 px style), a choice that is not chosen and a switch that is off show nothing in front (the grey
  discs and boxes are gone), the chosen one a small accent dot (`kite-files-menu-dot`), a switch that is on an
  accent tick; keys sit at the right in grey and read **Ctrl+Shift+1**, not GTK's "Shift+Ctrl+1"
  (`toolbar.windows_keys` moves such a key from the GtkAccelLabel to a label of its own). The dots and ticks are
  in `usr/share/kite/apps/files-menus.css`, loaded by app.py at **user priority + 5**: gtk-apps.css (user) and the
  dark sheet (user + 1) draw every menu radio and check, and in GTK 3 a priority beats a more exact selector.
  Every rule there starts with `menu.kite-files-menu`, so the other apps in kite-apphost keep their menus.
- **Sort:** Name, Date modified, **Date created** (`time::created`, statx; 0 where the file system has none, so
  those sort first ascending), Type, Size; Ascending, Descending. Group by is not done.
- **View:** **Extra large icons** (Ctrl+Shift+1; 144 px icons, 192 px pictures, not Windows' 256, so a folder
  of photos keeps ~150 KB a picture on the 4 GB Chromebook), Large, **Medium icons** (was "Icons", same layout),
  List, Details, **Tiles** (Ctrl+Shift+7: a 48 px picture with name, type and size beside it, an IconView like
  List), then **Compact view** (less room round each item in every layout; Details rows 36 → 30 px), then
  **Show ▸** Navigation pane (hides the side bar's slot; a narrow window keeps its Places button), Preview pane,
  Item check boxes (= selection mode), File name extensions (off: names shown without the last extension,
  folders and dot-files whole; rename and every action still use the real name), Hidden items. Small icons (4)
  and Content (8) are not here: List already is Windows' Small icons in shape.
- Navigation pane, Compact view and extensions are saved in Files' settings (`navigation`, `compact`,
  `extensions`) and apply to every tab; the right-click menu's Sort by and View are the same menus
  (`toolbar.sort_menu`, `view_menu`, `menu_look`), the View button shows the chosen layout's picture.
- **Tests:** tests/shell/test_files_menus.py (18; run here with a sandboxed stand-in runner, no pytest on this
  laptop), with the Files, icon theme, menu corner, title tab, Mica, theme mode and touch tests (320) still passing.
  Checked on screen from the worktree (grim, scale 1.25): both menus, Show submenu, Extra large, Tiles, Tiles
  compact without extensions or side bar, Details compact. Not checked: dark theme, a real install of the deb.
- **Battery:** none while idle (menus and layouts only). Extra large decodes bigger thumbnails once per folder.
- **Released 2026-12-15 as v2.3.12** (tag on the commit "Tests green for 2.3.12"), carrying the unreleased 2.3.9-2.3.11 work too
  (dialog corners, menus above the taskbar with plug-ins 0.5.33, Files Properties). CI's first test run failed on three checks: a
  41-character Hidden tooltip in properties.py, no polkit-agent phrase for org.kiteos.file-access, and the touch wiring test counting
  2 ItemFlash (Tiles makes 3); fixed before tagging. publish-debs green; `kite-update --check` on this laptop offers kite-shell
  2.1.40 -> 2.1.44, kite-storage 1.3.6, plug-ins 0.5.33 (not installed here yet).

## Notification list: kept through restarts, not grouped, click keeps it open (2026-12-15, RELEASED in KiteOS 2.3.13: kite-shell 2.1.45)

Owner: "notification list should preserve even when shell restart, app icon should be per app. click on the notification
popup card (the one above calendar) should not hide the notification card". Asked: "per app" = "notification should not
grouped"; the click = "notification list window above calendar" (the calendar pop-up's notifications card).
- **Kept** (kiteshell/notify.py): the history goes to `~/.local/state/kite/notification-list.json` (0600, dir 0700) one
  second after it changes (SAVE_MS, one write per burst) and in stop(); read in the server's __init__ (`Store.restore`), new
  ids go on from the highest saved one (else a new notification would have taken an old one's id and removed it from the
  list). image-data pictures are written as PNGs to `~/.local/state/kite/notification-pictures/` while listed
  (`tidy_pictures` removes the rest on each save). Same 50-entry cap; no age limit. A sender's stale replaces_id after a
  restart works as before (same app: replaced; another app's: new id).
- **Not grouped** (kiteshell/clock.py): `group_notes`, `group_head` and the per-app Clear button are gone; every row has a
  head line with the app's own icon (`notify.app_gicon`), its name and the time; summary and body under it. CSS
  `.note-head`, `.note-group*` removed from shell.css.
- **Click keeps the pop-up open**: `Calendar.act` closes only in the tablet layout's shade. The note is still dealt with and
  leaves the list, as before.
- Checked: test_notify_store.py (four new tests) + test_shell_xsh.py with a sandboxed stand-in runner (no pytest here); a
  live server on a private D-Bus with sandboxed XDG dirs (save, stop, start, ids 3/2/1, Clear all empties file and
  pictures); rows drawn off-screen with shell.css. Not checked: the real shell on screen (this laptop runs kite-shell 2.1.40).
- **Battery:** nothing new while idle; one small file write per change of the list (at most one a second).
- **Released 2026-12-15 as v2.3.13** (tag on 9f93cab, with the phone session's kite-phone 1.3.10 splash). The first proving run
  failed: statusbar.py's `note_apps` still called the removed `clock.group_key` (test_tablet_layout.py); it is
  `clock.app_key` now. Proving run 49564806715 test job green, then tagged; release run 49565549167 publish-debs green.
  `kite-update --check` on this laptop offered kite-shell 2.1.40 -> 2.1.45, kite-storage 1.3.6, plug-ins 0.5.33.

## Phone notifications already in the tray come across quietly (2026-12-15, KiteOS 2.3.14: kite-shell 2.1.46, kite-phone 1.3.11, companion 1.0.44)

Owner: "is there anyway for us to sync already happen notification (still on the notification tray on phone) to this
laptop?", then "build it quietly in the notification centre" (my recommendation, over a pop-up for each).
- **Companion 1.0.44** (kite-phone-companion, PhoneNotifications.kt + Events.kt): when the computer opens the events stream,
  `sendEarlier(out)` sends the tray's notifications to that stream only (Events.sendTo), newest MAX_EARLIER = 24, oldest first,
  through the same `describe`/`wanted` filter as live ones, each with `"earlier": true`. Posted on the main looper (sentWords
  is the listener's). onListenerConnected sends them to every stream when the listener is bound after the stream opened
  (the agent allows the listener and opens the stream at about the same time). sentWords is filled, so a removal on the
  phone still reaches the computer. Built only by CI (tag v1.0.44, run 49566002666); companion.MIN_VERSION 44 and
  scripts/phone-tools.conf pin it.
- **kite-phone 1.3.11** (extras.py `show_note`): an earlier one gets the hints `x-kite-quiet` (b) and `x-kite-time` (d,
  the phone's postTime in seconds). Live ones are unchanged. `companion.parse_event` carries `earlier` (only a JSON true).
- **kite-shell 2.1.46** (notify.py): `x-kite-quiet` = into the list only, the Do not disturb path ("silent", sender hears
  EXPIRED, so kite-phone keeps its note to answer from the list); a critical one still shows. `x-kite-time` sets
  Note.time (never later than now). `Store.record` keeps the list newest first BY TIME (an earlier one goes below newer
  ones; a full list drops one older than all kept), so the bell does not count old ones as unread. A quiet note with no
  replaces_id takes the row of a listed one with the same app, summary and body: the list survives a sign-out (2.1.45)
  but kite-phone's key -> id map does not, so a reconnect would otherwise add duplicates.
- Checked: test_notify_store.py (four new tests), test_phone_extras.py (one new), phone and notify modules (359 tests)
  with the sandboxed stand-in runner; CI test job on the branch (run 49566619528) green before the tag. Not checked: a
  real phone (no device run in this session).
- **Open:** the Windows and Mac ports read the same stream and will pop up every earlier notification once a phone has
  1.0.44 (they ignore "earlier"); give them the same quiet handling before using 1.0.44 with them. Also (older than this
  change): a notification removed on the phone closes its card here but its row stays in the list (CloseNotification
  only closes cards); the quiet ones now make that more visible.
- **Battery:** one burst of at most 24 lines (pictures 96 px) when the phone connects; nothing new while idle.
- **Released 2026-12-15 as v2.3.14** (tag on 58c362d; companion v1.0.44 released first from its own CI, run 49566002666,
  APK sha256 0784c2e0...59d7). Proving run 49566619528 test job green, then tagged; release run 49567357476 publish-debs
  green. `kite-update --check` on this laptop offers kite-phone 1.3.11, kite-shell 2.1.46 (plus 2.3.13's kite-storage
  1.3.6 and plug-ins 0.5.33). A `gh release create` made before the companion's CI finished would have made its publish
  step fail (the workflow creates the release itself): for the companion, push the tag only.

## Badges, picture quality default, Start icon, Back at an app's first screen (2026-12-15, KiteOS 2.3.15: kite-shell 2.1.47, kite-phone 1.3.12)

Owner, one session: "add dot/counter/badge to app that have notification in start menu and kite-phone", "makes the badges
red", "yes, bell red too"; "in kite-phone I want to set default picture quality for app streaming"; "change start menu icon
in the taskbar like the one in the chromebook os" then "or use android 17 on dekstop mode start menu icon"; "on app stream
dont let the app back to blank screen (back from app home screen that will close the app)".
- **Badges** (kiteshell/start.py `note_counts`, `badged`; start.css `.tile-badge`): every app tile (All apps, Recent,
  search, the phone's section) carries a count of its notifications in the list, "9+" over nine; a folder counts its apps.
  Matched by desktop-entry (`note_key`: lower case, no ".desktop"; a phone app's is phone.<id>.<package>), else by app name.
  Follows notify's "history-changed", no timer. The icon gets BADGE_ROOM = 8 px either side so the badge stands half out
  past its corner. **Phone app** (kite-phone Apps tab): reads the shell's saved list (`sessions.note_list_path`,
  ~/.local/state/kite/notification-list.json, kite-shell 2.1.45+) with a Gio file monitor; counts only the phone in use.
  Red `#e0323b`, white text, for these and for the bell's `.clock-badge` / `.status-badge` (were the accent colour).
- **Picture quality default** (sessions.DEFAULTS `quality`, 0 = Automatic, else a QUALITY_STEPS value; `default_quality(scale,
  chosen)`; agent `m_SetSetting("quality", "60")`; Phone app Settings > While apps are open > Picture quality, a
  ComboBoxText). Own windows only (scrcpy windows have no quality). A value that is not a step is ignored on save.
- **Start icon** (artwork/icons/kite-icons.py `start_launcher`, coloured app icon `kite-launcher`; panel START_ICONS
  picks it first): three dots and a magnifier, after Launcher3's ic_transient_taskbar_all_apps_search_button (shape only,
  drawn anew), in the old app grid's blue-to-violet gradient. Tried first: ChromeOS's ring, then a plain symbolic version
  ("too plan, make it kiteos style"). "Chromebook OS" (Googlebook OS) launcher art could not be found. COVERAGE.md
  regenerated (it was stale from the Files menus).
- **Task view icon** (kite-icons.py `kite-taskview`): the same two cards, now in Start's blue-to-violet gradient (the one
  behind 45 % paler), rounder corners (6.5), both a little smaller so the pair sits inside the frame Start's dots use (28 to 80; the old cards were cut at the edges).
- **Back at an app's first screen** (client/window.py `back_check_soon`, Session `check_after_back`; client/server.py
  `display_id_of`, `app_shown`, `APP_SHOWN_COMMAND`): the server's "New display: ... (id=N)" line gives the display; 0.7 s
  after the last Back (right click / kite-decor Back) one `dumpsys activity activities | grep` asks whether a task of the
  package is `visible=true` on display N; if not, START_APP without "+" (its task comes forward, or it starts at its first
  screen). Checked on the AQUOS (Android 17): the grep works, a closed app's display shows `visible=false`; the shown case
  was not seen live (no window open). Not covered: an app that closes itself, scrcpy windows.
- Checked: 450 tests with the sandboxed stand-in runner (now with a tiny pytest stub for parametrize/importorskip:
  /tmp scratchpad, not in the repo); tiles, the settings row and the icon drawn off-screen with the real CSS. Not checked:
  the real Start, taskbar and Phone app (this laptop ran kite-shell 2.1.40).
- **Battery:** nothing new while idle: badges follow a signal and a file monitor; one adb query 0.7 s after Back.
- **Released 2026-12-15 as v2.3.15** (tag on a335d0c). Proving runs 49572647530 (first icon) and 49574192399 (final)
  test jobs green, then tagged; release run 49575021323 publish-debs green. `kite-update --check` on this laptop offers
  kite-phone 1.3.12, kite-shell 2.1.47 (plus 2.3.13's kite-storage 1.3.6 and plug-ins 0.5.33). Latest moves to 2.3.15
  when its VM test passes (2.3.14 is Latest until then).

## Phone launch splash: no white line (2026-12-15, KiteOS 2.3.16: kite-phone 1.3.13)

Owner, with a screenshot of the splash on black: "please fix this white like above loading". The splash's empty
`Gtk.Box()` title bar (set so GTK draws the window client-side and kite-decor adds no bar) was shown by `show_all` and
the theme drew it as a 1 px strip across the window's top. Now `set_no_show_all(True)` keeps it hidden and the CSS clears
`.titlebar` too. Checked in the process with GTK: before, title bar visible and 1 px tall; after, hidden, 0 px; and on
screen over his black background (no line). Test: test_phone_core.py test_launch_splash_has_no_title_bar_line.
The Windows and Mac ports had no such splash (icon, name and spinner inside the frame); they get the icon-only splash
look as a port (Windows 1.1.8, Mac after 1.0.5).
- **Released 2026-12-15 as v2.3.16** (tag on 2f05d92; proving run 49583089376 test job green; release run 49583933002
  publish-debs green). This laptop already had 2.3.15 installed: `kite-update --check` offers only kite-phone 1.3.12 -> 1.3.13.
  Ports: Windows 1.1.8 released with the icon-only splash (CI draws it: artifact `splash-preview`); Mac 1.0.5 tagged directly
  (owner: Mac CI too slow, release from the tag run), Mac splash to follow as 1.0.6.

## New icons for everything (2026-12-15, KiteOS 2.3.17: kite-shell 2.1.48, kite-storage 1.3.7, kite-phone 1.3.14)

Owner, one session: "redefine all kite os app icon so it match kite os icon style like start menu and task viewer"; "not the
same color, I mean the vibe is the same, but keep the icons professional and nice"; "do research for icon... as complete as
the one in windows"; "go ahead with this set, also make the icon more complete"; "also generate the icon for 3rd party apps".
- **Recipe** (artwork/icons/kite-icons.py, "The apps, in the style of Start and Task view"): `front()` a main shape between two
  neighbouring hues (TONES), `behind()` one layer 45 % paler, `gap()` the white gap where they overlap, `white()` details. An
  app's tone is in TONE_OF (a test fails if one is missing). `joined=True` on a path made of overlapping pieces: its light rim
  is then drawn from the silhouette (a stroke showed the seams). Start, Task view and the kite mark are unchanged.
- **Research:** Microsoft's app icon guidance (one metaphor, two hues lit from the top left, few layers, no letters unless
  needed); coverage against the Windows Tools folder, the AppLocker inbox app list, freedesktop's naming specification,
  Flathub's 300 most popular apps and Stack Overflow's survey.
- **The set:** 857 drawings and 950 other names (was 455 and 332). Coloured: apps, Settings pages, folders (signs and eleven
  colours; Files' icon picker lists them by itself), devices, file types, dialogs, emblems, battery, weather.
- **Other makers' apps** (`brand()`, `also()`): KiteOS's own drawings under the names the .debs, Flathub and vendors use; this
  replaces "third-party apps keep their own icons" (2026-12-02). Not listed = own icon. Trademarks: said in the release notes.
- **Web apps:** Brave writes `Icon=` as a file path, which no theme can replace. kiteshell/appicon.py `of(info)` shows the
  theme's drawing of the same name instead (only for pictures under icons/hicolor; phone apps are not touched). The ID in the
  name is SHA-256 twice of the app's manifest address, 32 hex digits as a to p (tested). The window switcher (compositor,
  kite-preview.hpp) still shows a web app's own picture.
- **App Centre** (`themed_icon`): the theme's drawing before the catalogue's picture.
- **Cost:** nothing while idle. Other names are links in the .deb (scripts/build-packages.sh; copies in git, for Windows) and
  in the dark-surface copy (kitedarkicons.py VERSION 5). On this laptop: theme 3.6 MB on disk (was 3.2), dark copy made once
  in 0.53 s (was 0.35 s) and 3.9 MB. The N4020's time is not measured.
- Start's icon cache also looks at when a file was put there (ctime): a package's files carry their build time.
- **Released 2026-12-16 as v2.3.17** (tag on 9a67df9; proving run 49600968780: test and debs green; release run 49603458867
  publish-debs green). build-debs.sh and build.sh now install python3 (build-packages.sh runs the icon generator). Latest moves
  to 2.3.17 when its VM test passes. Not seen on the real taskbar, Start and App Centre before the release.

## Icons sharp everywhere (2026-12-16, released in KiteOS 2.3.19: kite-shell 2.1.49, kite-storage 1.3.8, kite-phone 1.3.15, plug-ins 0.5.34)

Owner, with a screenshot of Files in dark mode: "please check why the icon looks pixelate?"; "the light icon too?"; "not just
files, but in all place makesure the icon always looks sharp no metter the size". Two faults, one over the other:
- **Dark mode** (kitedarkicons.py): the dark-surface copy held the original as an `<image>` inside the filter. librsvg 2.60 draws
  an embedded SVG at the element's 48 px and stretches it (old and new copies are equal pixel for pixel at 48 px and differ at 16,
  24, 96 and 144). `inline_svg` puts the drawing itself inside the filter; what cannot be parsed, or has no known size, still
  goes in as an image, as PNG-only icons do. VERSION 6. Copies load in 0.38 s for 631 (were 0.43 s), 3.1 MB (were 3.9 MB).
- **Scaled screens, light and dark:** pictures loaded by hand as a GdkPixbuf are shown one pixel per unit; on the Fujitsu
  (125 %, GTK scale 2) they were stretched. New shared `kitepic` (/usr/lib/kite/ui): `surface`, `file_image`, `scale_of`. Used
  by Files (all views, preview pane, Properties), the notification list, the phone's media line in Quick settings, the password
  prompt, Task view's desktop cards, Settings' pictures, Preview's filter strip and the Phone app. App Centre asked
  `get_primary_monitor()` for the scale; Wayland has none, so it was always 1 (screen_scale now).
- **Window switcher and taskbar peek** (kite-preview.hpp): of an app's PNG icons the smallest was taken (16 px, stretched); now
  the smallest that is large enough. Icons sit on whole device pixels. A web app's own picture gives way to KiteOS's drawing.
- **Files' photos** get 4/3 of the pixels each way on a scaled screen (THUMB_DENSITY), which is what 125 % needs, not GTK's 2:
  about 260 KB a picture at Extra large instead of 150 (2x would be 590). At 100 % nothing changes (the Chromebook).
- tests/shell/test_sharp_pictures.py fails on any new plain pixbuf in a Gtk.Image, a cell or a drag, and on the primary monitor.
- Looked at: Files' views, the copies and the small pictures drawn off-screen at scale 2. Not yet on the real desktop. The
  plug-ins compiled in build-compositor run 49642360635 (the commit before this one, with the frame fix below).
- **Battery:** nothing new runs; icons are made once per size and kept.

## No see-through line round a maximised window (2026-12-16, released in KiteOS 2.3.19: plug-ins 0.5.34)

Owner, with a screenshot of Grab maximised: "why on full screen mode there is transparent line around the window?"
- **Cause:** `kite-decor` left its 1 px margin at the left, right and bottom of a maximised window and drew only its
  see-through line there, so the window behind (VS Code) showed. Every window with KiteOS's own title bar had it (phone
  windows, foot, some Qt and X11 apps). True full screen never did.
- **Fix** (kite-decor.cpp, `border_on`): no margin and no line on an edge the window is tiled to. A snapped window keeps
  the line only on its inner edges. Floating windows are unchanged, and a restored window gets its old size back (Wayfire
  keeps the outer size and works the margins out again).
- **Compiled by CI (run 49642360635), not seen on the screen yet.** Look at a phone window and foot: maximised, snapped left and right, full screen, and restored.
- **Battery:** nothing new runs.

## The notification list is a history (2026-12-16, for KiteOS 2.3.19: kite-shell 2.1.50, kite-phone 1.3.16)

Owner: "when notification open dont remove the notification in notification list, once notification in, keep notification
until I clear or delete notification (show x icon on the top right of notification list)"; "notification list will behave
like notification history"; "the badges in app menu should count as unread notification, not all notification. I can read
notification by open it/marks as read".

- Opening one (its card, its row, a button) used to `forget()` it; now `Store.mark_opened` marks the record `read` and
  `opened` and it stays. Out of the list only by its x, a swipe sideways, or Clear all. A sender that withdraws its notification only takes
  the card away (as before). A newer version of the same notification (same id) still replaces its row.
- Marking as read without opening: a tick beside the x of an unread row, and "Mark all as read" by Clear all while anything
  is unread (`Store.mark_read`: `read` only; the sender is told nothing, so the row's buttons still work). An unread row's
  title is bold, a read one's is not. A click on a row with nothing to open marks it as read.
- The badges count the unread (`notify.is_unread`): the bell, Start's tiles, the status bar's app icons, the Phone
  app's tiles (`sessions.note_counts`, from the saved list; hence kite-phone).
- Once opened, a sender has been told it is closed and hears nothing more (`notify.finished`): its buttons are no longer
  shown, and a click starts its app. Resident notifications and files (x-kite-file: screenshots) keep theirs.
- `HISTORY_KEEP` 50 -> 200, the oldest making room. The list makes `ROWS` (30) rows and 30 more near the end of a scroll,
  so opening it costs less than 50 rows did (Fujitsu: 18-23 ms to make them at any length; 200 at once took 174 ms with layout).
- A picture in a folder that does not last (the phone's contact photos in XDG_RUNTIME_DIR, deleted when the notification
  closes) is kept small with the record, as image-data is.
- The x: 16 px (was 12), level with the row's head line, tooltip "Delete".
- Battery: nothing new runs; the list file is written as before, up to 4 times as long.
- Checked: the real server on a private bus in headless cage (card opened, withdrawn, button pressed, row clicked again, x,
  Clear all, saved and read back) and a picture of the list; the real Start in a headless Wayfire: its tiles' badges followed
  each step, open or closed. Not tried on the installed shell yet. Open: which app a Brave web app's notification names
  (WhatsApp Web), so on which tile its badge lands.

## Phone apps open as a card on the right (2026-12-16, for KiteOS 2.3.20: kite-phone 1.3.17)

Owner: "Kite Phone: always open new app stream window on the right side of the screen like a side card".
- New `kitephone/sidecard.py`: the window keeps its size and goes 8 points from the work area's right edge, in the middle of
  its height. Wayfire opens every window in the middle, so `kite-phoned` moves it on the compositor's "view-mapped" event
  (`await_window`, from `spawn`, so a retry is placed too); the look every 250 ms stays as a fallback while the launch icon is up.
- The launch icon places itself the same way (`--size` is the coming window's size) and draws nothing until it is there.
- Several apps open on top of each other at the same place. The phone's own screen (Phone screen) opens in the middle as
  before. A window opened again (quality, fit switch) goes to the right too, as it went to the middle before.
- **Battery:** one connection to the compositor while a window is awaited, closed once it is there; no new timer.
- Checked in a headless Wayfire with the installed plug-ins: at its place 4-5 ms after it opened (under a frame). Not tried with
  a real phone. The Windows and Mac editions are not changed.

## Phone apps: maximum frame rate (2026-12-16, for KiteOS 2.3.20: kite-phone 1.3.17)

Owner: "I also want to set maximum fps in the kite phone".
- Both choices sit at the right end of the tabs' row ("put this setting and also picture quality setting on the front page on
  the top right, align with tab"; moved out of Phone settings): `build_picture`, a drop-down each, the gauge for quality as on
  a phone window's own button. `Fold` makes them one button with both lists when they would push the tabs off the centre
  (under about 900 px). Centred from 640 px up with all three window buttons; smallest window still 360 px.
- The frame rate: Automatic, 60, 45, 30, 20, 15 fps (`max_fps` in ~/.config/kite/phone.json,
  `sessions.FPS_CHOICES`; D-Bus `SetSetting max_fps N`). For windows opened after the change, the phone's own screen too.
- A chosen rate is used as it is (owner: "battery saver, poor link and wifi fps only apply when I choose automatic"):
  Automatic alone has 60 by cable, 30 on Wi-Fi and in Battery saver, 20 on a poor link. The bit rate is the connection's as before: 60 fps on Wi-Fi shares the same 2 to
  6 Mbit/s, so fast scenes look softer, and a busy 2.4 GHz link may stutter (why Automatic is 30).
- No step over 60: Android draws a display made for another screen at 60.
- **Battery:** Automatic changes nothing; 60 on Wi-Fi or in Battery saver decodes and sends twice the frames (not measured).
- Checked: the real Phone app against a stand-in agent (choices saved and shown, widths 360 to 980). Not tried with a real phone.

## The phone side card sits at the bottom (2026-12-16, for KiteOS 2.3.21: kite-phone 1.3.18)

Owner, after 2.3.20 was tagged: "anyway the window should align to bottom ya, especially on landscape". `sidecard.spot`: 8 points
above the taskbar (the work area's bottom) instead of the middle of the height; a window too tall still starts at the top. The
launch icon is in the middle of the coming window (`--size`, its height too). Checked in a headless Wayfire as before.

## Brightness and volume keys move by 2 % (2026-12-16, for KiteOS 2.3.22: kite-shell 2.1.51)

The owner asked for a smaller step. `STEP` in `kiteshell/osd.py` is 2 (it was
5), and the Quick settings sliders use the same step for the wheel and the
arrow keys. Brightness down now stops at 2 %, not 5 %. A held key repeats as
fast as before, so 0 to 100 % takes about 1.3 s.

A backlight with few levels (10 to 20 on some computers) would round most 2 %
steps to no change, so `Brightness.step` always moves at least one level
(`test_brightness_key_always_moves`). No cost while idle: nothing new runs.

Checked: `test_media_parse.py` and `test_autobright.py` through a stand-in
for pytest. Not tried with the real keys.

## Paired Bluetooth devices connect by themselves (2026-12-16, for KiteOS 2.3.22: kite-shell 2.1.52)

Owner: "automatically try connect to paired bluetooth on startup". His choices: the one used last first, one speaker or
headphones only; after sign-in, after waking, and when Bluetooth is switched on.
- **Why nothing did before:** headphones and speakers call the computer when they are switched on; one that was on already
  waited. BlueZ reconnects only after a lost link. LE mice and keyboards always came back by themselves.
- New `kiteshell/btconnect.py` (rules in docs/DESKTOP2.md). No setting for it; phones are never called.
- TLP is not in the way: it switches Bluetooth off only on unplugging or a change of power mode. Bluetooth that is off stays off.
- **Battery:** idle, four D-Bus matches and no timer. A round calls each device that does not answer for about 5 s, twice at
  most. The 5 s is Bluetooth's usual page timeout, not measured here.
- Checked: tests/shell/test_btconnect.py (stand-in runner, no pytest on the Fujitsu); the module against a fake BlueZ and
  logind on a private bus; the order read from the Fujitsu's real BlueZ. **Not tried with a real speaker, a real sign-in or
  a real wake:** have the OontZ on, then restart, and hibernate and open the lid. `~/.local/state/kite/session.log` says
  "kiteshell.btconnect: connected to ...".

## Taskbar size in Settings (2026-12-16, for KiteOS 2.3.22: kite-shell 2.1.53)

Owner: "adjust taskbar size on setting". Settings > Appearance > Taskbar > Taskbar size, a slider as the dock's: 32 to 72 px,
the mark at the usual 40 (shell.ini `kite-shell taskbar_size`, live; Reset the desktop clears it). Desktop layout only; the
tablet layout's dock keeps its own Dock size.
- `panel.bar_metrics`: app buttons, their icons and marks grow with the bar; clock, tray and quick-settings icons at half that
  rate. `bar_css` is a style sheet over shell.css and is empty at 40, so the usual bar is drawn exactly as before.
- `size_dock` sizes both the bar and the dock; what used a fixed 40 (Start, pop-ups, desktop icons, "when a window covers it",
  Settings' dialogs) now reads `autohide.HEIGHT`, the height in force.
- **Fixed on the way:** with Text size Largest the bar drew 46 px high but kept only 40 free, so it lay over the foot of
  maximised windows. `bar_room` keeps what the clock's two lines need; also what stops a 32 px bar with large text.
- A window that is not maximised stays where it is when the bar grows, so its foot may be under it until it is moved.
- **Battery:** nothing new runs; the bar is laid out again only when the setting changes.
- Checked in a headless Wayfire (1366 x 768): six sizes, text at 125 and 150 %, auto-hide, tablet layout and back, Start, a
  maximised window following, a tray icon, the real Settings slider. **Not tried on the installed shell,** nor with the
  on-screen keyboard up at another size.

## Battery percentage beside the icon (2026-12-16, for KiteOS 2.3.22: kite-shell 2.1.54)

Owner: "add setting to show battery percentage". Settings > Battery > Show battery percentage, off by default (shell.ini
`kite-shell battery_percentage`, live; Reset the desktop clears it); the row is there only on a computer with a battery.
- "87 %" after the battery's icon, the last one, on the taskbar (`show_battery_words`; its size follows Taskbar size) and on
  the tablet layout's status bar (`set_status(..., charge)`). Quick settings showed it already, whatever the choice.
- **Battery:** nothing new runs: the number is the one the icon's UPower signal already brings.
- Checked in a headless Wayfire with the Fujitsu's real battery reading: the real switch on and off, the bar at 32, 40 and
  72 px, the status bar, back to the taskbar. Not tried on the installed shell.

## Black lines round tooltips (2026-12-17: kite-shell 2.1.56)

Found while looking for why DBeaver "dont display correctly, especially when hover something", but **not what the owner meant**:
that was whole areas going blank, see "DBeaver's blank areas" below. This one is a KiteOS fault every GTK 3 app had.
- **Cause:** the tooltip's 1 px border was see-through (`alpha(@theme_fg_color, 0.14)`), but GTK 3 tells the compositor that the
  whole tooltip is opaque, so nothing is repainted under the border. On each frame of kite-animate's fade-in the border was
  drawn over itself and went dark, or kept stray pixels. Not the screen scale (1.0 and 1.25 alike), nor
  `enable_opaque_region_damage_optimizations`.
- **Fix:** the same shade as a solid colour (`mix()`), in gtk-apps.css and, for dark mode, kite-dark.css. The fade stays.
  **Keep the outer border of any GTK 3 tooltip solid;** tests/shell/test_tooltip_border.py checks both files.
- **Battery:** nothing new runs.
- Checked in a headless Wayfire with the fade on, against the same tooltip without it: DBeaver 26.3.0 in light mode (up to 1,407
  wrong pixels a hover before, none after) and a small GTK 3 app in light and dark (up to 953 before, none after). GTK 3 menus
  were right before and after. **Not tried on the installed shell;** gtk4-apps.css has the same see-through border, not tested.
- DBeaver's AI Chat panel is a separate matter: it needs libwebkit2gtk-4.1-0, which KiteOS does not install.

## Edit launcher (2026-12-17, for KiteOS 2.3.23: kite-shell 2.1.57)

Owner: "when right click on apps in start menu, give me option to edit the launcher/.desktop, make gui to edit that".
Start > right-click an app (All apps, a folder, search results) > **Edit launcher…** opens `kite-launcher-editor ID`, an app
in the shared host: a form (name, icon, description, command, start in, search words, terminal) and the file as text. Phone
apps have no such menu: the phone writes their launchers.
- `kiteapps/launcher.py` does the work, without GTK. The package's file is never touched: a copy with the same id goes to
  `~/.local/share/applications`, and Restore the original deletes it. A launcher that is only there is changed in place.
- **A wrong command is refused**, because GLib drops a launcher whose program is missing: the app would vanish from Start.
- A changed command also goes into the launcher's other commands that begin the same way (New window), and removes
  `DBusActivatable`, which would start the app past the command. A changed name removes its translations.
- The copy gets `TryExec` = the app's program, so it goes from Start when the app is removed.
- **kite-gpu** keeps its copies in the same folder: the launcher inside its wrapping is edited, then wrapped again.
- A picture chosen as the icon is copied to `~/.local/share/kite/launchers`.
- **Battery:** nothing runs until it is opened, and nothing stays after.
- Checked in a headless Wayfire with the real Start: edit, wrong command, save, Start's new name, restore, broken text, the
  icon list, 360 x 400, dark. Tests: tests/shell/test_launcher_editor.py (stand-in runner). **Not tried:** the installed
  shell, the Browse… and Choose a picture… file dialogs, a computer with two graphics chips (kite-gpu's part is tested).

## One look for every toolkit (2026-12-17, for KiteOS 2.3.23: kite-qt-style 1.0.0, kite-shell 2.1.58, plug-ins 0.5.35)

Owner: "can we customize the ui of each engine to follow kite os language?", then "try harder to make every toolkit looks
similar with kiteos". Other people's Qt 5, Qt 6, GTK 3 and GTK 4 apps now have the controls of KiteOS's own.
- **Qt:** a style and an icon engine of our own (`qt/kite-qt-style`, its README has the details), his choice over a Kvantum
  theme (Debian's pulls in Qt 5 and Qt 6). The package needs no Qt and is 0.6 MB, so every KiteOS has it. `kite-session` sets
  `QT_STYLE_OVERRIDE=kite`; colours come from `~/.config/kite/qt-colours.conf` (kite-accent), live while apps run.
- **Qt's title bars** are the compositor's (`kite-decor`, `undecided_t`): an app that leaves the choice open is told "server".
  `QT_WAYLAND_DISABLED_INTERFACES` left kite-session; the squeezed dialogs it was there for are gone. kite-install keeps its own.
- **Qt's missing parts:** KiteOS installs no Recommends, so Qt apps came without Wayland, GTK dialogs and SVG pictures.
  `kite-storage install` (App Centre) now adds them with a Qt app (`qt_parts`), and says so. Plain `apt install` does not.
- **GTK 3 and 4:** `gtk-plain.css` and `gtk4-plain.css`, added by kite-accent to the theme copy (a theme is below the style
  sheets apps carry; gtk-apps.css is above them). `LOOK` in kite-accent is in its state: change it when the copies must be made
  again. GTK 3 calls dialogs `dialog`/`messagedialog`, not `window`: `with_dialogs()` writes the rules for them too.
- **KiteOS's own windows are left out** by the class `kite-own` (`kitetheme.mark_own`, wraps the constructors). **Never an
  emission hook for this:** it runs for every widget, half-made ones too, and crashed the Text Editor.
- **A new package and kite-update:** kite-shell only Recommends kite-qt-style. A Depends would stop the whole update on a
  machine whose kite-update does not know the package yet; the new one, run again after updating itself, adds it (NEEDED_BY).
- **Text size, fonts, high contrast:** Qt reads none of them from GTK's settings, so the shell runs `kite-accent --qt`
  (`panel.send_look`) when one changes; under high contrast the style draws lines and muted words in the full text colour.
- **Title bars** kite-decor draws have the window's own colour (`thememode.page`, sent with the accent in `look_layer`, which
  now comes after `theme_layer`) and the title semi-bold in the middle (owner, 2026-12-17; on the left until then).
- **Qt apps already there:** `kite-update` ends with `kite-storage qt-parts`, which adds what they lack. A failure is only said.
- **Electron:** nothing new. A KiteOS colour theme for VS Code is open; what is inside other Electron apps is theirs.
- **Battery:** nothing runs while idle: one inotify watch per Qt app; a busy progress bar draws only while it can be seen.
- Checked in a headless Wayfire with Qt, the compiler and wayfire-dev unpacked into a folder: every control in both Qts, GTK 3
  and GTK 4 (`tests/toolkits`), light, dark, mixed, live switches, 1.25; FeatherPad, VLC, DBeaver, yad, ONLYOFFICE (unchanged to
  the pixel). KiteOS's own apps are the same to the pixel in light and dark. The update from 2.3.22 simulated with apt: five
  packages, then kite-qt-style on the second pass. **Not tried:** the installed session, a real click
  or touch on a Qt menu, hover and pressed states by hand, the ISO, `scripts/build-qt-style.sh` in CI, test-storage.sh (root).

## DBeaver's blank areas under the pointer (2026-12-17, for KiteOS 2.3.24: plug-ins 0.5.36, kite-shell 2.1.59)

Owner, with a screenshot: in DBeaver rows, tabs, headings and buttons vanish when the pointer moves over the window; "can we do
anything other than using x11?". Two faults that only show together:
- **SWT's (DBeaver's, Eclipse's):** it paints outside the part of the window it reports as changed. When an overlay scroll bar
  fades in it reports a few thin strips and clears the rectangle round them. Its own picture has the holes under any compositor
  (read from its shared memory); on X11, and where only the reported part is copied (cage), they never reach the screen.
- **Wayfire 0.9's:** it holds each window's texture without saying so to wlroots (`n_ignore_locks`), so every commit copied the
  whole window, holes included.
- **Fix:** new plug-in `kite-damage` (how: compositor/kite-wayfire/README.md), in `OWN_ADDONS` of kite-shell-config. No change to
  DBeaver, native Wayland, sharp at 1.25.
- **Not the cause** (each tried): the theme, gtk-apps.css, kite-animate, the other KiteOS plug-ins,
  `enable_opaque_region_damage_optimizations`, the scale, GTK's pixel cache and GDK_RENDERING, refresh rate, focus, window size.
- **Do not use `SWT_GTK4=1`:** Java's AWT loads GTK 3 beside it and DBeaver hangs at the start; with DISPLAY hidden it starts, but
  Export data does nothing. `GDK_BACKEND=x11` works, a little soft at 1.25.
- **Battery:** no timer; one comparison per commit and less copied for every app that draws in shared memory. Compositor
  processor time over 20 s of moving the pointer over DBeaver: 2.57 s before, 1.42 s after; idle the same.
- Checked in a headless Wayfire with all of KiteOS's plug-ins, the same pointer sweeps with and without: DBeaver's table
  properties and data grid, floating and maximised, at 1.0 and 1.25; Files, Text, Calculator, App Centre and the GTK 3 gallery equal
  a full redraw pixel for pixel; X11 and GTK 4 windows; 12 resizes, minimise, Task view, programs killed, the plug-in unloaded
  and loaded with windows open. **Not tried on the installed session, with Qt or phone windows, or on another graphics chip.**
  All plug-ins build from this tree with Meson, no warnings, 14 of 14 tests (locally, tools unpacked in a scratch folder); the last
  check ran that kite-damage beside the installed 0.5.35 plug-ins. build-compositor.yml then built 0.5.36 (14 of 14) and its
  package loaded in a headless Wayfire without errors; the full test suite passed on GitHub. Released on the owner's word
  without a try on the installed session: if parts of a window stop updating, suspect this plug-in first.

## Close buttons that stopped short of the window's edge (2026-12-17, for KiteOS 2.3.25: kite-shell 2.1.60)

Owner, with a picture of Brave in the GTK theme: the close button's red ended 6 px before the window's edge; then "check
possibility it happen on other apps that use same toolkit". Not from the new look: both faults were there before it.
- **Brave, Chromium, Chrome and Electron apps with GTK's buttons** build a bare `headerbar.header-bar` (a class GTK itself no
  longer sets, so it selects only them) and read each size alone. A negative margin does not pull a button over the bar's
  padding there, and `button + button` never matches. They get no padding, even spacing, and buttons as tall as the tab strip.
- **GTK 3 windows with buttons in the title bar**, file choosers and dialogs too: those buttons stretched the bar to 40 px round
  36 px caption buttons, which left 2 px above and below. They are 28 px high now (`gtk-apps.css`), so the bar stays at 36.
- **Battery:** style sheets only.
- Checked in a headless Wayfire by pointing at the close button (stipc) and measuring the red against the window's geometry:
  no gap at the right or the top in GTK 3 (6 kinds of window), GTK 4, libadwaita, Qt 5 and 6, VLC, KiteOS's apps, Brave
  (window, maximised, web app, and all with `--gtk-version=4`) and VS Code with the native title bar. At 1.25 within 1 px.
  VS Code's own title bar has its own round buttons. **Not tried:** Firefox and Thunderbird, the installed session.

## The shell crashed when an app was ended from its tray menu (2026-12-17, for KiteOS 2.3.26: kite-shell 2.1.61)

Owner: "kite-shell crash when I exit app from tray in taskbar". Two segmentation faults in `shell-crash.log`, each in the second
Cloud Tunnel Manager (Avalonia) ended. In the tray since it was written; not from a recent change.
- **Cause, in libdbusmenu-gtk:** `build_client()` connects the menu to its client's "root-changed" with a bare pointer and
  `dispose()` never disconnects it. The client holds a reference to itself while a click waits for its answer (1 s at most). A
  program that ends on its own "Exit" never answers, so the client outlives the menu that `Item.destroy` has just freed,
  hears that the program has gone, and calls `root_changed()` on the freed menu.
- **Fix:** `tray.destroy_menu()` disconnects that handler, then destroys the menu. Both places that destroy one use it.
- **Battery:** nothing runs; one disconnect when a menu is dropped.
- Checked in a headless Wayfire with the shell's real `Tray`: the old code crashed at the first Exit, every time, with the real
  Cloud Tunnel Manager and with a test item that calls `os._exit` in its own click; the new code came through 64 exits of the
  two, 24 of them with `MALLOC_PERTURB_` set so that a read of freed memory shows. **Not tried:** the installed session.
- A line "dbusmenu_menuitem_get_parent: assertion ... failed" in `shell.log` after such an exit is harmless: the library looks
  up the parent of an entry that is gone, gets NULL and returns.
- To see a native crash of the shell without installing anything: unpack gdb and the -dbgsym packages (debian-debug) with
  `dpkg -x` in a scratch folder and run the part under it; faulthandler shows only the Python side.

## Windows on whole screen pixels (2026-12-18, for KiteOS 2.3.26: plug-ins 0.5.37)

Owner: "why cloud tunnel manager seems blurry?", at 125 % on the 1920 x 1080 laptop. Two causes; only the second is fixed.
- **X11 apps are enlarged (not fixed).** Wayfire 0.9 has no scaling for XWayland: such an app draws at 100 % and is stretched.
  `xwayland-satellite` 0.8.3, built in a scratch folder, cures it (Avalonia finds 1.25 by itself; about 41 MB while it runs), but
  Cloud Tunnel Manager then opened taller than the screen, and menus, clipboard and drag and drop were not tried. Packaging it
  is undecided. Wayfire 0.11 has `force_xwayland_scaling`.
- **Every app was softened by where its window stood (fixed).** At 125 % one place in sixteen is on whole screen pixels. The
  rule, its limits and the figures are in compositor/kite-wayfire/README.md, kite-place; `[kite-place] whole_pixels = false`
  turns it off.
- **Screens the scale does not divide evenly** (1366 x 768 at 125 %, 1920 x 1080 at 175 %) have no sharp place: Wayfire stretches
  the whole picture. `grim` rescales its picture on those; read pixels with `wf-recorder -c rawvideo -x bgr0 -m rawvideo`.
- **Battery:** nothing runs while idle. A window's commits are listened to until it has been measured, three seconds at most,
  after it opens, is resized or the scale changes. Power use not measured.
- Checked in a headless Wayfire with the owner's plug-in list: Brave (KiteOS's frame and its own) opened, moved, dragged,
  resized and on another desktop at 1.25 and 1.5, at 1.25 on a turned screen, and unchanged at 1.0; Cloud Tunnel Manager through
  satellite; GTK 3 windows still cascade and keep their size; 25 windows killed while opening. The package from
  build-compositor.yml gave the same results. **Not tried:** the installed session, phone windows, two screens, Firefox, a
  change of scale with Brave open (it did not redraw at the new scale there, with the old plug-in either).

## Settings beside Power in Start (2026-12-17, for KiteOS 2.3.27: kite-shell 2.1.62)

Owner: "I want setting beside power button on start menu". The same icon, name and order (Settings, then Power) as at the foot
of Quick settings. It runs `kite-settings` itself (`Start.run_tool`, shared with Edit launcher), so it works with the Settings
launcher hidden too. No test of its own: the button needs a screen.
- **Battery:** nothing runs.
- Checked in a headless Wayfire: light and dark, the click opens Settings and closes Start, Tab. **Not tried:** the installed shell.

## Notes (2026-12-18, released in KiteOS 2.5.0: new opt-in package kite-notes 1.0.0, kite-system 1.5.14, kite-storage 1.3.12; 2.5.1: kite-notes 1.0.1; 2.5.2: kite-notes 1.1.0)

Owner: "note taking apps in kite os, that can create using typing/touch/pen (toggle between touch and pen, default touch, when
pen active, touch become panning the sheet), choose the paper size in a notebook (whole notebook), sync through github, export
a page, selected pages or the whole notebook to PDF/PNG ... offer as additional feature in kite store"; then "automatically
detect for pen" and "also add option to encrypt notebook". Research first (GoodNotes, Notability, OneNote, Samsung Notes,
Xournal++, Rnote, Saber, Joplin, Obsidian Git); decisions from two question rounds: all four extras (pictures, PDF import, shape
snap, search typed text); pattern per notebook with a per-page override; **sync = a folder the owner chooses, and when it is in
a git repository Notes commits every save and pushes 30 s after the last one** (he dropped the GitHub sign-in and the Google
Drive idea for this: git's own credentials, any git host); the first pen stroke switches to Pen only; encryption per item.

- **Package** `kite-notes` (Python + GTK 3 + kiteui, app id `org.kiteos.Notes`, `/usr/lib/kite/notes`): opt-in like the
  Firewall (kite-update `EXTRAS`, App Centre `KITE_EXTRAS`, dropped from the ISO in build.sh). Its app icon is kite-shell's
  amber `kite-notes` (already in the KiteOS theme), tool icons are its own (`/usr/share/kite/notes/icons`, fill-only so GTK
  recolours them in dark mode). Depends on git, gir1.2-poppler-0.18 and python3-cryptography. Preview stays the PDF viewer;
  Notes is offered under Open with (a PDF opened with it is imported as a notebook).
- **On disk** (kitenotes/model.py): `<folder>/<notebook id>/notebook.json`, `pages/<page id>.json`, `assets/`. Plain JSON
  written the same way every time, one page item per line, lengths in 0.01 mm, pressure 0-255, format version 1. Default folder
  `~/Documents/Notes`; settings of this computer (never synced) in `~/.config/kite/notes.json`.
- **Merging** (model.merge_page/merge_notebook, driver `kite-notes-merge`, attributes `/usr/share/kite/notes/gitattributes`,
  passed only on Notes' own git commands with `-c`): items by id; changed on one side takes that side; changed on both, the newer
  ("t") wins and text keeps the older as a copy; deleted on one side and changed on the other is kept; additions from the other
  computer go after this one's. The window also merges before each save when the file changed under it (a pull landed).
- **Sync** (kitenotes/sync.py): one worker thread, git commands in order with timeouts, never a prompt (no askpass, ssh
  BatchMode, hooks and gpg signing off for Notes' commits), commits only the notebook folders, never pushes a branch that holds
  other commits, never touches a merge or rebase of the owner's in progress. The push after closing finishes in a detached
  `python3 -m kitenotes.sync push`. Status line at the foot of the side column ("Synced at 14:32", no clock timer).
- **Input** (kitenotes/canvas.py): Touch draws (default: a finger writes, two fingers move and pinch; a palm is ignored while the
  pen is near or for 0.6 s after) or Pen only (a finger moves the page). The first pen stroke switches to Pen only with a note and
  Undo, until the owner presses the toggle once (`mode_chosen`). The pen's eraser end and a side button held while writing
  erase. Mouse writes; middle button pans; Ctrl+wheel and a touchpad pinch zoom. KiteOS' compositor turns a finger held still into
  a right click: that opens the page menu.
- **Tools:** pen with pressure, highlighter (one layer per page, overlaps do not darken), eraser (whole strokes or part of a
  stroke, along the whole swipe), lasso (move, resize by the corner handle, recolour, duplicate, cut, delete), text boxes
  (sizes Normal/Large/Heading/Title, bold, colours), pictures, PDF pages as backgrounds, shape snap (hold the pen still 0.55 s:
  line, arrow, triangle, rectangle, circle, ellipse; the highlighter straightens), undo/redo (200 steps), search of titles and
  typed text (accent-insensitive). Export (kitenotes/export.py): vector PDF or PNG at 150/300 dpi of this page, ticked pages or
  the whole notebook, with or without the paper pattern.
- **Encryption** (kitenotes/crypt.py): password per notebook (at least 8 characters, NFC), scrypt N=2^16 (64 MB) to a master
  key kept in memory until Notes closes or Lock now, HMAC-derived AES and file keys; every item AES-256-GCM on its own with id,
  time and kind readable (kind and time bound as associated data), so merges and the push after closing work without the
  password; unchanged items keep their ciphertext (small git diffs); title encrypted; pictures and PDFs sealed under keyed names
  with a nonce from the keyed hash (the same picture on two computers is the same file: no git conflict); commit messages name
  such a notebook by id only. Crash-safe changes: Encrypt writes the settings before any page (plain items open in an encrypted
  notebook); Change password first stores the new settings with the old key sealed under the new one ("previous"), so a crash
  half-way leaves a notebook the new password opens completely; Remove writes plain pages before notebook.json loses the
  settings. A locked notebook is never written (model.save_page refuses). A key that stops fitting (password changed on another
  computer) is dropped; with the notebook open, Notes asks for the new password at once (cancelled: it closes, unsaved writing
  is not kept because it could only be written readable). Encrypting an existing notebook warns that older versions stay in
  the repository's history. A forgotten password cannot be recovered.
- **Menus:** right click (or a finger held still) on a cover or a page picture is caught by the FlowBox/ListBox and finds the
  item by position (handlers on the children never ran); the page's right-click menu on the canvas carries the page entries
  itself (one menu per click); Rename and Delete are in the open notebook's More menu too.
- **Small windows:** below 1100 px the tools lose their words, below 860 the toggle's word, below 700 Insert picture goes into
  More, below 600 the five tools fold into one button, below 480 Redo goes into More; the options pill scrolls sideways.

**Battery cost.** Nothing runs while Notes is closed. While it is open and idle nothing wakes: the only timers are the save
(1.5 s after a change), the push (30 s after a save), the shape-snap hold while the pen is down and the 8 s pen note. Pages are
kept as pictures at the current zoom (6 at most, none over 18 Mpx), so writing redraws only the area of the new stroke. Not
measured on the Chromebook.

**Tests.** `tests/test-notes.sh` (in run-all.sh): `tests/notes/run.py` (no pytest needed; HOME, XDG_* and git's global config
point into a scratch folder before anything is imported) with the model, merge, sync against a bare repository and two clones,
export, PDF import, shapes, editing, search and encryption; then package checks (launcher, desktop file, icons fill-only and all
present, CSS loads, attributes, opt-in registration, timers). A scripted drive of the real window in a headless cage (every tool
through the canvas's own handlers, touch events through the touch handler, pen detection, encryption, export, search) and
screenshots in light, dark and at 420 px wide: `tests/notes-ui/run.sh [OUT]` (cage, grim; sandboxed HOME; not in run-all.sh,
CI has no compositor) runs three drives of the real window: every tool and input path (50 checks), every menu entry and dialog
path with the modal parts stubbed (30), and git sync with a second clone through a local bare repository, including a password
changed on the other computer while the notebook is open (12). Dialogs show only as top-level windows in cage. Two independent
code reviews ran (13 findings, then 9); everything they confirmed is fixed and has a test.

**2.5.1 (kite-notes 1.0.1), found with the owner's real pen on the Fujitsu** (a logged copy of the window on his screen,
`event` signal hook, a scratch copy of his notebook): (1) PyGObject hands `get_axis()` as a bare float, and `get_state()` as a
(found, state) pair, on the Gdk.EventButton/EventMotion a handler receives; the canvas unpacked a pair and every pen stroke died
on its first point (fingers and mouse never read pressure). `Canvas._pressure`/`_state` take both shapes; the UI drive's stand-in
pen events now return the real shapes. (2) GTK 3 on KiteOS's Wayfire never delivers proximity-out to the widget, so the palm
guard's "pen is near" flag stayed set and no finger could write in Touch draws after the pen was used: the guard is now
PALM_MS after the last pen event (hovering sends motion all the time the pen is near). (3) The title bar's minimum width
followed what was showing (874 px with the tool names), and the names were hidden only once the window was narrower: the
tools and the Touch/Pen button are now kiteui.Squeezers (names and icons, icons only, one tool button). (4) The title-bar
tools' track was the bar's full height: `/usr/share/kite/shell/gtk-apps.css` gives title-bar buttons 26 px and 3 px margins
at GTK's user priority, above any app style sheet, so Notes loads `notes-chrome.css` at USER + 5 for its title-bar rules
(other KiteOS apps with a pill group in the title bar are affected the same way; not changed). Floating bars: round
buttons, the ScrolledWindow's viewport transparent and room for the shadow (it was clipped into a grey box).

**2.5.2 (kite-notes 1.1.0), owner's next round:** four pens (`"pen": "ballpoint" | "fountain" | "pencil" | "marker"` on a
pen stroke; render.width_factor per pen; pencil = the stroke as a group at 85 % masked by a fixed 64 px graphite grain
pattern tied to the paper, PENCIL_GRAIN_MM; marker constant width; strokes without "pen" keep the 1.0 curve), each pen
with a width slider (owner: "make the stroke width a slider", "the smallest is more small", "default is 0.1mm"):
prefs.WIDTH_RANGES per pen, the highlighter, shapes and the eraser, logarithmic, a hairline at the fine end, the pen's
default 0.1 mm; switching pens keeps the place along the slider; prefs written 600 ms after the slider stops. Shapes tool (`shapes.make`:
line, arrow, rectangle, ellipse, triangle dragged corner to corner, stored as a marker stroke with `"shape": kind`).
Pen only is one round icon toggle (owner: "pen active or not", "icon only is ok"), lit while on, greyed out and shown off
(notes-chrome.css opacity, because KiteOS' pill style sets the text colour outright) unless the computer has both a touch
screen and a pen; the pen turns it on every time it writes (owner: "every time a pen writes"; the "Pen found" note the
first time in a session; `mode_chosen` is gone): GdkSeat capabilities and
slaves (TOUCHSCREEN, PEN/ERASER, TABLET_STYLUS), followed by the seat's device-added/removed signals;
`KITE_NOTES_INPUTS=touch,pen` stands in for the hardware in tests; without a pen `Canvas.pen_available` is False and a
finger writes whatever was chosen. On a narrow window the title bar's tool Squeezer falls to an empty box and a vertical
icon pill (`kite-notes-rail`) floats at the left of the page (owner: "floating on the left side of window").
Speed (owner: "very laggy" after writing a while, then "zoom is laggy when page full", then a "crash"): the stroke being
written is drawn a piece at a time on one reused ARGB layer (only the last stroke's patch cleared); a finished pen stroke is
painted onto the cached page picture (`Canvas._grow_cache`; the ink is the top layer) instead of a full redraw; the
side-column picture is made from the canvas's cached picture at the save; while scrolling or zooming (and SETTLE_MS = 200 ms
after) the cached picture is stretched, and the sharp one is drawn on a worker thread (`_render_later`, thread-local
Poppler/pixbuf caches in render.py) while the app keeps reading input. The "crash" was Wayfire dropping the app: each pencil
stroke's grain layer covered the whole page, so a sharp redraw of a page with 19 pencil strokes took 1.3 s at 120 % and 4.3 s
zoomed in; the layers now cover the stroke's box (0.1-0.2 s), and the longest main-loop stop measured after a pinch on a full
page is about 30 ms. Fountain pen: pressure from 0.08 (floor) over 0.6 of full scale to 0.15-2.75 x the width, times a nib
factor by direction (NIB_ANGLE -40 degrees); pencil: alpha from pressure, a 0.18 mm grain stretched 2 x across and a 0.9 mm
density cloud, a rough second pass. The invisible "Pen found" note (a crossfading Revealer keeps its size) took pen presses
at the foot of the page: it is hidden whenever it is not shown.
Checked: the UI drives, screenshots (pens, shapes, the toggle with and without a pen, 420 px with the strip), a benchmark of
100-150 strokes (writing and pinch-zoom against 2.5.1), and the owner's real pen in a logged test copy on his screen. In cage a
narrowed KiteOS window loses its close button off the screen edge (the Firewall too): a cage artefact, not the app.

**Not done / to check on the device:** the pen's eraser end and side button, real fingers and
the compositor's held-finger right click, a real push to GitHub, the installed .deb, Mica on the real desktop, the Chromebook's
speed with a long notebook, and the new-notebook dialog's height (705 px with the password fields) on a 768 px screen.

## A dot for the pen, everywhere (2026-12-19: plug-ins 0.5.38, kite-shell 2.1.65; released in KiteOS 2.5.3)

Owner, on the Fujitsu (Wacom pen and touch screen): "make pen cursor become dot instead of mouse cursor ... I mean everywhere".
- **What:** new plug-in `kite-pen-dot` (how and why: compositor/kite-wayfire/README.md, "A dot for the pen"). While the pen is
  near the screen the pointer is a 6 px dark dot with a light ring (the eraser end: a 10 px ring), in every app and on the
  desktop, and no app can change it (GTK, Brave and Wayfire's own "crosshair" are refused while the plug-in holds a
  cursor-hiding reference). Pen away: nothing shown. The first mouse or touchpad event brings the normal pointer back, the
  app's own shape included (a shield, as kite-touch's, gives the app a fresh enter). Fingers: unchanged.
  `kite-shell-config set kite-pen-dot enabled false` turns it off at once (back: `unset`).
- **Shipping:** in `kite-wayfire-plugins` 0.5.38 (needs `build-compositor.yml` first); `kite-shell-config` adds it to
  `[core] plugins` (`OWN_ADDONS`, after kite-touch and kite-edge, before kite-hang) whenever the .so is installed, and
  kite-session runs `kite-shell-config build` at every sign-in, so **no maintainer-script migration**: an updated machine
  gets it at the next sign-out and sign-in (a new plug-in is not loaded into the running session). kite-shell 2.1.65 depends
  on plug-ins >= 0.5.38.
- **Battery:** no timer, no polling, nothing composited. The dot is the cursor's own picture (hardware cursor plane where
  there is one); per pen event a few comparisons and a look-up of the screen under the pen, per mouse or touchpad event one
  comparison; the picture goes to the graphics chip only when it changes. Nothing without a pen. Not measured on the device.
- **Checked:** `meson test` 16 of 16 (new `pen-dot`: the rules, 200 random event sequences, the picture at ten scales), all
  plug-ins build with no warnings (tools unpacked in a scratch folder); in a headless Wayfire 0.9 at 125 % with Wayfire's
  `stipc` test pen and a GTK 3 text entry, photographed after each step (I-beam, dot near/moving/writing, nothing after
  proximity out, I-beam back with the mouse, desktop, finger, unload and reload with the dot showing, off and on). The first
  load found a real fault, fixed: `<wlr/interfaces/wlr_buffer.h>` needs `extern "C"` (the plug-in did not load).
  tests/shell/test_compositor_pen_dot.py; test-system.sh 420 passed, the 7 known failures (kite-run-app, kite-accent).
- **Not tried:** the real Wacom pen (hover, writing, side button), its eraser end (stipc has only a pen), Brave, XWayland
  apps, the lock screen, a second screen at another scale, KiteOS Notes (its pen palm guard does not depend on the cursor),
  build-compositor.yml.

## Ready for every day: security updates, screen sharing, backup, encryption, clipboard, emoji, screen reader (2026-12-19, released in KiteOS 2.6.0: kite-shell 2.1.66, kite-system 1.5.15, kite-storage 1.3.13)

The owner asked for an audit of "what is still missing for a daily-use OS" and then "fix all of this". Choices he
made: only Debian security fixes install by themselves (everything else is announced); backups are readable rsync
snapshots; work on `wip/daily-use`, pushed for CI before his review; xdg-desktop-portal-wlr, unattended-upgrades,
rsync and python3-pytest installed on the Fujitsu (Orca not). Built by five parallel builders in worktrees, merged,
then an independent review (three findings, all fixed in a66b839). Release notes: docs/release-notes/2.6.0.md.

### Automatic security updates and "Updates are ready"
- kite-system Depends unattended-upgrades + powermgmt-base (both on the ISO). /etc/apt/apt.conf.d/60kite-updates is
  read after Debian's 20auto-upgrades / 50unattended-upgrades and decides: `#clear` of the origins, only the two
  Debian-Security patterns; OnlyOnACPower, not on metered connections, no reboot, no autoremove of any kind (unused
  dependencies, new unused ones, kernels), MinimalSteps, nothing at shutdown. Checked with `apt-config dump`
  (APT_CONFIG over a copy of a real apt.conf.d) and unattended-upgrade's own get_allowed_origins(). Debian's
  apt-daily/apt-daily-upgrade already need mains power (ConditionACPower).
- /usr/lib/kite/kite-updates-count writes /var/lib/kite/updates.json after every apt update (Post-Invoke-Success)
  and installation (DPkg::Post-Invoke): python3-apt, no lock, ~0.2 s, never fails apt, nothing in a chroot. After an
  apt update, at most once in 20 h, it starts `kite-update --check --json` as a transient unit (not in Battery saver,
  not metered, 120 s limit). kite-update: `--check --json`; the release list is fetched gzip-compressed (2.9 MB -> 250 kB).
- kite-shell kiteshell/updates.py: Gio monitor on the state file, one notification ("Updates are ready", app name
  "Updates") through the shell's server; it opens `kite-app-centre --page updates`. Announced only when something new
  that does not install by itself waits (~/.local/state/kite/updates-announced.json); 20 s after sign-in. Our cards'
  ids are trusted for the shell's lifetime only (review fix).
- Closed in 2026.12.13 (see its section): App Centre's "Update all" (`kite-storage update`) ran `apt-get autoremove --purge` after the
  upgrade (user-started; cryptsetup on encrypted systems is now protected by a manual mark). The per-row Update marks
  a package manual; the page does not run apt update itself.

### Screen sharing in browser calls
- The portal had no ScreenCast or Screenshot: kiteos-portals.conf said default=gtk, GTK implements neither, and
  wlr.portal's UseIn does not name KiteOS. kite-shell Depends xdg-desktop-portal-wlr (0.7.1, on the ISO) and
  kiteos-portals.conf names `wlr` for org.freedesktop.impl.portal.ScreenCast and .Screenshot. Whole screens only.
- /etc/xdg/xdg-desktop-portal-wlr/KiteOS: chooser_type=dmenu, chooser_cmd=kite-share-picker, max_fps=30,
  exec_before/exec_after = kite-share-sign on/off. kite-share-picker: one screen = answered at once with no window;
  two or more = a sysdialog card with a tile per screen (name, size, a grim picture shown through kitepic so it is
  sharp at 125 %), arrows/Enter/Escape, declines after 120 s.
- kiteshell/screenshare.py: a red kite-screen-share-symbolic at the front of the tray (so also on the tablet status
  bar) while $XDG_RUNTIME_DIR/kite/screen-share exists; xdpw runs exec_before for the first share and exec_after when
  the last ends; a crashed xdpw is caught by watching its bus name. Sign out now also stops xdg-desktop-portal-wlr and
  xdg-desktop-portal, so the next session reads the portal config.
- **Tried on the Fujitsu** (user-level copies of both config files, portal restarted, then removed and restarted
  again): the portal offered ScreenCast and Screenshot; a full CreateSession/SelectSources/Start gave a 1536 x 864
  stream (node 130); the sign file appeared while sharing and went when the session closed; the picker card with a
  real and a made-up screen drew right and timed out to "declined". Not tried: Brave itself (no pipewiresrc here to
  pull frames), the sign in the installed shell.
- Battery: idle = one inotify watch (+ xdpw idle in poll); sharing = at most 30 frame copies a second.

### Backup of the home folder (Settings > Backup, after Apps)
- A drive (found by filesystem UUID wherever it is mounted) or a folder; each backup is
  "<place>/KiteOS Backups/<host> <user>/YYYY-MM-DD HHMM", written into .in-progress and renamed only on success.
  ext4/btrfs/xfs/f2fs: -aHAX --link-dest; NTFS: hard links without Unix owners/permissions; exFAT/FAT: one copy,
  updated in place, symbolic links skipped and counted. --delete only ever acts inside .in-progress.
- Engine /usr/lib/kite/kite-backup (kiteshell/backupengine.py): run [--auto], prune, status, stop; nice 19 + ionice
  idle; flock; rsync dies with it; exit 23/24 = done with notes. Retention: all of 24 h, one a day for 14 days, a week
  for 12 weeks, a month after; under 10 % free (or under the last change) the oldest go, but a deletion that frees
  under 1 % of the drive (at most 1 GiB) ends it (review fix: hard-linked backups free next to nothing). Only
  date-named folders directly inside the backup folder are ever deleted, never links.
- Excludes /usr/share/kite/backup/excludes (+ ~/.config/kite/backup-exclude); a backup place inside home leaves out
  only its own "KiteOS Backups" folder (review fix: it left out the whole top folder). Choice ~/.config/kite/backup.json,
  results ~/.local/state/kite/backup.json.
- kiteshell/backup.py starts `kite-backup run --auto` when the drive is mounted, 2 min after sign-in and 30 s after a
  wake, if Automatically is on, the last good backup is over a day old and Battery saver is off. Notifications through
  the shell (Do not disturb applies). Eject from Files: the backup stops on GIO's mount-pre-unmount.
- kite-shell Depends rsync (on the ISO, in the CI test container).
- **Tried on the Fujitsu:** the page in a Settings run from the branch on a private bus with a sandboxed home; two real
  runs of a fake home into a scratch folder (unchanged files share an inode, .cache left out). Not tried: a real USB
  drive (ext4, NTFS, exFAT), the shell part live, eject during a backup, the wake trigger.

### Encrypted installs
- "Encrypt system" (Calamares, erase disk, LUKS1 with /boot inside) could not have started: Calamares' fstab step
  writes /crypto_keyfile.bin into crypttab only if the file exists, and KiteOS ran luksbootkeyfile after it ("none" +
  keyscript=/bin/cat = no key). Now right after unpackfs, as in Debian. cryptsetup-initramfs was not on the ISO, and
  cryptsetup came only with calamares-settings-debian, so Calamares' packages step (remove + autoremove per try_remove
  entry) purged it: that is what ran `apt-get --purge autoremove` on the Fujitsu on 2026-12-13.
- Both are on kite-base.list.chroot now; installer/disk-encryption (shellprocess@kite-encryption, before "packages")
  marks them manual and sets UMASK=0077 on encrypted installs, auto on unencrypted ones (removed as before, start-up
  image unchanged). crypttab options luks,discard,keyscript=/bin/cat. finish-install's fallback EFI pointer runs
  cryptomount -u first when /boot is encrypted. resume= is the ext4 UUID inside the mapper; cryptroot (local-top) runs
  before resume (local-premount).
- kite-system postinst: a crypttab entry -> apt-mark manual cryptsetup cryptsetup-initramfs (every update).
  kite-storage root_disk, App Centre and Task Manager find the disk under dm-crypt (lsblk -s, sysfs slaves);
  kite-storage's "this is the internal disk" guard missed it.
- VM test: input `encrypted` on vm-test.yml and the manual build-iso.yml (never on tags): encrypted install, GRUB
  passphrase by OCR, checks, hibernate + resume, a Secure Boot start. Artifact vm-test-build-encrypted; screenshots
  crypt-33-inst-encrypt, 80-crypt-grub-passphrase, 81-crypt-login, 84/85 resume, 86 Secure Boot.
- Open: GRUB's unlock time on the N4020 (estimated 10-30 s, PBKDF2 calibrated at 2 s on the installing machine);
  options if it is too slow: a low-iteration key-file slot + key-slot=1, or unencrypted /boot + LUKS2/argon2id.

### Clipboard history, emoji panel, screen reader
- Super+V: clipboard history, off until "Turn on" (card) or Settings > Keyboard > Clipboard history (shell.ini
  clipboard_history). One `wl-paste --watch kite-clipboard-hook` while on; last 25 texts (1 MB) / PNGs (5 MB), 0600
  files in $XDG_RUNTIME_DIR/kite/clipboard/items, never CLIPBOARD_STATE=sensitive; off clears it. Pick = wl-copy
  --type, then Ctrl+V (Ctrl+Shift+V in terminals, insert.TERMINALS) from the shell's own virtual keyboard
  (kiteshell/vkbd.py; never the input method).
- Super+. / Super+;: emoji panel from GTK 3's emoji resource (/org/gtk/libgtk/emoji/en.data), search, groups,
  Recent (24, ~/.local/state/kite/emoji-recent), skin tones. Typed, not pasted: through kite-osk's input method when it
  runs ($XDG_RUNTIME_DIR/kite/osk-type), else the shell's virtual keyboard. The clipboard is left alone.
- Ctrl+Super+Enter: screen reader. Settings > Accessibility installs Orca + espeak-ng (~80 MB, 18 MB download) through
  pkexec kite-storage install; GSettings screen-reader-enabled is the switch; the shell starts/ends `orca --replace`
  and starts it at sign-in. Orca is not on the ISO. On Wayfire Orca has no global key grabs: its own Insert commands
  may only work inside GTK 3 and Qt apps.
- kite-shell Depends fonts-noto-color-emoji (already on the ISO).
- **Tried on the Fujitsu:** the virtual keyboard typed "a👍🏽é" into a real GTK window and Ctrl+V pasted; `wl-paste
  --watch` with the hook stored text and a PNG, a repeat moved to the top. Not tried: the Super+V and Super+. cards in
  the installed shell, XWayland apps, the kite-osk commit route, Orca.

### Tests and what is left before the release
- tests/shell: the two known failures only (test_driver_window_data, test_report_name_and_folder: this laptop's
  driver survey and xdg-user-dirs). New files: test_updates_notify, test_screenshare, test_backup,
  test_disk_encryption, test_cliphist, test_emoji, test_screenreader. CI test job green (with shellcheck).
- CI: manual build-iso.yml run 50461486584 on a48abc7 with `encrypted=true`: test, debs, iso and vm-test all green,
  90 PASS / 0 FAIL (UEFI, Secure Boot, stick, BIOS, and every Encrypted row: GRUB passphrase, one question then
  login 53 s later under KVM, root on dm-crypt, cryptsetup manual, key file and initrd 0600, hibernate + resume into
  the same session, Secure Boot start). The first run (50456349766) failed only "Encrypted: hibernation ready":
  --check ran as the serial console's user, whom logind answers "challenge"; it runs as root now.
- The owner installed the CI-built packages on his other laptop (not the Fujitsu, which stayed on 2.5.3), signed out and in, tried Super+V, Super+., screen sharing in
  Brave and Settings > Backup with a USB stick: "all works, release it". Before that, the plan was: the owner installs the CI-built
  kite-shell/kite-system/kite-storage, signs out and in, and tries Super+V, Super+., screen sharing in Brave, Settings
  > Backup with a USB stick and the "Updates are ready" card.

## WhatsApp Business icon; web apps found in any browser profile (2026-12-20, released in KiteOS 2.6.1: kite-shell 2.1.67, plug-ins 0.5.39)

Owner: "whatsapp business icon for kite-os". His WhatsApp Business is a Brave web app of web.whatsapp.com in a
second profile (`--profile-directory=Default_2`, Name=WhatsApp Business), so it showed Brave's own picture: the
theme only had `brave-<id>-Default`, and one address cannot tell WhatsApp from WhatsApp Business.
- **Icon:** `whatsapp-business` in artwork/icons/kite-icons.py: the WhatsApp bubble and green with a round white B
  (a stem and two arcs; a blocky B from STROKES was tried first and dropped after the preview). Judged at 16 to 96 px
  on light and dark (rendered through GdkPixbuf: rsvg-convert is not on this laptop).
- **Shell (kiteshell/appicon.py, 9a4e0c7):** a Brave/Chrome/Chromium/Edge/Vivaldi web-app picture
  (`<browser>-<32 letters a-p>-<profile>`) asks the theme for the app's name as a slug first
  ("WhatsApp Business" -> `whatsapp-business`), then the file name, then `<browser>-<id>-Default`; a hicolor hit does
  not count. Any other picture: file name only, as before. Side effect, accepted by the owner: a web app named like a
  KiteOS app ("Music") gets that app's drawing. Checked on his launchers: WhatsApp and YouTube Music keep the same
  pictures (now by name), WhatsApp Business gets the new one.
- **Plug-ins (d9b3c05):** the same order in the window switcher, Task view and title bars: new
  compositor/kite-wayfire/src/kite-web-icon.hpp (pure, meson test `web-icon`), used by app_icon() in kite-preview.hpp.
  Not compiled on this laptop (no g++); build-compositor.yml run 50607348944 on wip/web-app-icons: green, meson test
  17 of 17 (web-icon included), no warnings.
- **Shipping:** kite-shell 2.1.67 (theme + appicon.py) depends on kite-wayfire-plugins >= 0.5.39. No migration: the
  theme and lookups are read at start; the plug-in change needs a sign-out and in.
- **Battery:** nothing runs; up to two more icon look-ups per web app, once (the plug-ins cache per app).
- **Checked:** tests/shell/test_appicon.py and test_icons_theme.py 21 passed. The full `pytest tests/shell` run
  ends at about 95 % with exit 1 and no summary when it reaches test_touch_cancel_heals.py; 98684b8 does the same,
  and the file passes 5/5 alone: an earlier test's left-over GTK state, not this change (a separate session was
  suggested to find it).
- **Release:** the owner said "release them" after the plug-in build; notes docs/release-notes/2.6.1.md.
- **Not tried:** the installed shell and plug-ins on his machine (Start, taskbar, window switcher, Task view).

## Icon search in Change icon; bolder caption glyphs in Brave (2026-12-20, for KiteOS 2.6.2: kite-shell 2.1.68)

Owner, with a picture of his WhatsApp Business web app in Brave's GTK look: "look at maximize button" (its square had
no left side). Then: "In change icon dialog I want to be able to search icon".
- **Brave's glyphs (3f0bcf4):** the icon files are whole at every size. Chromium (ui/gtk/nav_button_provider_gtk.cc)
  draws the button at the next whole scale (2 at 125 %) with gtk_render_background and gtk_render_icon on
  `headerbar.header-bar button.titlebutton.<kind>`, shrinks it to the screen's scale, and shrinks it again where the
  bar is lower than the 40 px buttons (a web app's bar). The theme's 1 px lines could drop out there. gtk-apps.css now
  gives that bare header-bar `-gtk-icon-shadow: 1px 0, 0 1px, 1px 1px` in currentColor: three copies of the glyph, so
  lines are 3 px instead of 2 in Chromium's picture (about 1.9 px on the 125 % screen); colours follow hover, backdrop
  and the white close glyph on red. GTK, libadwaita, Qt and KiteOS's own windows do not match the selector. Chromium
  reads the icon by name (`window-*-symbolic`, 16 px), so a separate thicker icon for Brave alone is not possible.
- **Checked:** the four buttons in three states drawn as Chromium does, in a sandboxed cage, before and after (2 -> 3
  px). Brave itself would not draw its own title bar in a headless Wayfire (it asked for the compositor's frame with
  the plug-ins and without), so **not tried in Brave**, nor GTK 4 mode (`--gtk-version=4`, gtk4-apps.css unchanged).
- **Icon search (7899c46):** kitefiles/properties.py `pick_icon`: "Search icons" field with the focus, FlowBox filter
  on the icon name (`search_words`, `icon_matches`: every typed word somewhere in the name; - and _ count as spaces),
  "No icons match.", Enter keeps the chosen icon or takes the first shown, a hidden choice is unselected. Searches the
  dialog's own list only: Brave web-app pictures are named by id (`brave-<id>-Default`), so "whatsapp" does not find
  them. Checked in a sandboxed cage: empty, "whats", "zzzz", "doc fold" (Applications list).
- **Battery:** nothing runs; a filter pass per keystroke while the dialog is open.
- **Tests:** test_files_properties.py and test_other_toolkits.py, 44 passed. The full `pytest tests/shell` again
  stops at about 95 % without a summary (known, see 2.6.1); test_existing_apps.py::test_driver_window_data fails on
  this laptop with and without these changes (it reads the laptop's drivers).
- **Release:** the owner said "commit both ... then release all"; notes docs/release-notes/2.6.2.md.
- **Not tried:** the installed shell (Files' dialog) and Brave on his machine.

## Brave's caption glyphs on whole pixels after a resize (2026-12-20, for KiteOS 2.6.3: kite-shell 2.1.69)

Owner, after 2.6.2: "please use 1 px for title bar right icon like before, and make it render correctly when resize";
then "after you confident enough, release it". The 2.6.2 bolder glyphs (-gtk-icon-shadow) are taken out again.
- **Correction to the 2.6.2 entry:** Brave 1.101 (Chromium 159.0.8154.113) styles a web app's buttons as
  `headerbar.header-bar` too, like a tabbed window (the `default-decoration` path in Chromium's source is not used for
  them). A web app's bar is 28 DIP, so Chromium shrinks the 40 px buttons by 0.7 to 32 x 28; that is not the fault.
- **Cause, reproduced:** Chromium (ui/gtk/window_frame_provider_gtk.cc, GetFrameThicknessDip) measures its frame from
  the theme's window shadow: the first non-transparent pixel of `window.background.csd > decoration`, which the
  theme's `0 11px 23px` layer put at 46 px left and right, 35 above, 57 below. At 125 % only a multiple of 4 DIP is a
  whole number of screen pixels, and kite-place rounds the whole surface (shadow included) to one after every resize,
  so the window, and the caption buttons that Chromium pastes from its right edge as finished pictures
  (nav_button_provider_gtk.cc renders them at 2x and downscales), sat half a pixel off and were resampled. In a
  headless Wayfire with kite-place, after real drag-resizes (stipc), the maximise glyph lost its left side every time;
  widths not rounded by kite-place gave three different looks in a cycle of 4 px.
- **Fix (gtk-apps.css):** the same shadow with that layer at `0 12px 24px` for ordinary CSD windows only (not pop-ups,
  maximised, full-screen, tiled, solid, unified or `.kite-own` windows; focused state only, Chromium measures that one),
  ring in `alpha(@theme_fg_color, 0.12)` (= the theme's black 0.12 in light, white 0.12 in dark). Chromium's frame is
  48, 36, 48, 60 then (checked with a Python copy of its measurement). Other GTK 3 windows keep their surface size
  (the theme's transparent 30 px ring sets it: a probe window 85/70/85/100 with and without).
- **Checked in the rig** (headless Wayfire 1920 x 1080 at 125 % with kite-decor, kite-place, move, resize, grid,
  stipc; a throwaway profile holding only the WhatsApp Business web-app registration, signed out): web app after six
  drag-resizes and a tabbed window after five: the same whole glyphs every time; tabbed maximised: restore and close
  whole. The glyphs are Chromium's own 2x-then-1.25 picture of the theme's 1 px icon, so a line covers one screen pixel
  and a faint neighbour; a 1 px line on exact pixels would need Chromium to draw at 1.25.
- **Not checked:** half-screen tiling, 150 % and 175 % (insets are multiples of 4, so it should hold), the installed
  session, Electron apps. While a drag is in progress the size is not rounded yet, so the glyphs can flicker until the
  drop. Also found: Brave's own title bar appears only for installed web apps and tabbed windows; `--app=URL` windows
  and `--disable-gpu` runs ask for KiteOS's frame, which is why the first rigs showed no GTK buttons.
- **Battery:** style sheet only.

## The apps you had on Windows (2026-12-20, for KiteOS 2.7.0: kite-shell 2.1.70, kite-storage 1.3.14)

Owner, after an audit "what is still missing for a daily-use laptop, I used Windows before": "do this" on four items
(Flathub, files in Start search, Clock/Sound Recorder/Paint/disk-space viewer, double-click font install), then "also
build the mic and camera in use indicator". Decisions asked up front: Flathub on for all, Debian first; full indexing
like Windows (LocalSearch: names and contents; he overrode the lighter search-as-you-type); Settings > Storage (not an
app); commit on v2.x, audit, release when confident. Built by six parallel builders in worktrees, reviewed by four
independent reviewers (one Flatpak file blocker, about 25 should-fix and nits, all fixed with regression tests).
- **Flathub** (kite-storage): `Depends: flatpak`; `/etc/flatpak/remotes.d/flathub.flatpakrepo` (conffile; key
  `6E5C05D979C76DAF93C081354184DD4D907A7CAE`, **expires 2027-06-14**: a test warns 90 days ahead, fetch the file again
  then) applied offline by postinst (`flatpak remotes --system`; a removed Flathub stays removed). App Centre merges
  AppStream's own Flathub catalogue (PoolFlags.LOAD_FLATPAK) with Debian's, one row per app, Debian first, Source
  dropdown on the app page; catalogue fetched only when App Centre opens and the copy is a day old, never on a metered
  connection unless Check for updates is pressed. Root subcommands in /usr/sbin/kite-storage: flatpak-install (ref,
  ID, or a file with `--expect-name|--expect-ref --expect-url --expect-runtime-repo`: root copies the file to
  /var/tmp, reads it with GKeyFile like flatpak, refuses duplicate groups/keys and anything that differs from what App
  Centre showed), flatpak-remove, flatpak-update (Update all reports a partial success when Flathub is unreachable),
  flatpak-unused-size (no root), flatpak-clean. Sizes include a missing runtime; a room check warns below need + 1 GB.
  kite-session puts Flatpak's export folders AFTER /usr/share. First app costs ~500 MB download, ~1.4 GB on disk
  (oneko measured). Open: Flathub GTK 3 apps get Adwaita (the portal has no accent-color in
  xdg-desktop-portal-gtk 1.15.3, so kiteos-portals.conf's comment saying it does is wrong); the "updates available"
  count does not include Flathub (would need the network); GL/codec extensions (~300 MB) are not in the shown size.
- **File search** (kite-shell): Debian 13's indexer is `tracker-extract` (Provides localsearch; `tracker-miner-fs` and
  `tracker` are empty transition packages), queried with tinysparql + gir1.2-tsparql-3.0. `kiteshell/indexer.py`
  starts it 30 s after sign-in (its XDG autostart is OnlyShowIn GNOME/KDE/XFCE), pauses it with PauseForProcess in
  Battery saver (tied to the shell's bus name), retries a refused pause. `60_kite-search.gschema.override`: the six
  library folders + home non-recursive, throttle 0 (measured: throttle only stretches the same work and costs a third
  more energy), first crawl on mains only, .git folders searched (their hidden .git skipped). `kiteshell/filesearch.py`
  + Start's Files section (bound SPARQL values, stale results greyed and never opened by Enter), web row on Brave
  Search, `kite-files --search TEXT`. Settings > Search (new page after Apps; `search_index` in shell.ini;
  `~/.config/kite/search-excluded` lines `made:`/`kept:` so a person's own .trackerignore is never deleted).
  Measured: 5,000 files indexed in 2.8 s of 3–4 s CPU, 0 CPU idle, ~31 MB resident, queries 1–10 ms.
- **Settings > Storage** (kite-shell `kitesettings/storage.py`, `pages/storage.py`): categories from one cancellable
  scan (0.47 s for 96,721 files here), clean-ups that list and ask (only known-safe caches ticked; search index never
  offered; Downloads by mtime/ctime because installs are noatime, to the Trash); root helper `/usr/lib/kite/kite-clean-apt`
  (polkit org.kiteos.clean-apt).
- **Font Viewer** (`kite-fonts`, NoDisplay, default for font MIME types in /etc/xdg/mimeapps.list): renders an
  uninstalled file through a private Pango font map; Install (~/.local/share/fonts) or for everyone through
  `/usr/lib/kite/kite-font-install` (polkit org.kiteos.fonts; checks, streams, O_NOFOLLOW/O_EXCL). Settings >
  Appearance > Fonts lists families in idle batches.
- **Paint** (`kite-paint`, `kitepaint/`): Windows 11 Paint without layers; tile undo with a RAM budget; picture limit
  a sixteenth of RAM (62 Mpx on 4 GB, 100 Mpx cap), size read from the header before decoding; Edit in Paint in Preview
  and Screenshot. UI drive: tests/paint-ui/run.sh. GIF opens, cannot be saved (GdkPixbuf).
- **Clock** (`kite-clock`): alarms are two unit files each in ~/.config/systemd/user (enabled under timers.target, no
  WakeSystem, missed by over a minute = quiet "Missed alarm"); timers and snoozes are transient systemd-run units with
  unique names, all systemctl calls through one worker. Ring = critical notification (passes DND) + sound for at most 5
  min. Alarm tones from artwork/render-sounds.py.
- **Sound Recorder** (`kite-recorder`): pulsesrc → MP3/Opus/WAV in Music/Recordings; pause without a gap; finishes the
  file when the window goes (also at sign-out) with a 5 s fallback; a cut-short WAV is repaired at the next start.
- **Microphone and camera signs** (`kiteshell/privacy.py`, tray beside the screen-share sign): microphone from the
  shell's existing `pactl subscribe`; camera from inotify on capture nodes + one /proc fd scan per burst, PipeWire
  camera users through pw-dump; auto brightness's own reads excluded by verified pid/path; face sign-in not shown (as
  Windows Hello). 0 extra wake-ups idle (measured). Looks settle 150 ms after a burst (cap 1 s) and a new user must
  still be there 300 ms later, so device listings never flash the sign; the price: a camera held for under about
  0.5 s (one frame) does not light it (the camera's own light still does). ALSA capture straight from /dev/snd counts
  too. Apps are named with the taskbar's .desktop Name ("Brave Web Browser").
- **Testing lessons from this round:** run every tests/shell suite with a scratch HOME/XDG_* (an existing test,
  test_tablet_layout::test_toggle_keeps_the_other_layout, wrote the real shell.ini; fixed), `--basetemp` in a scratch
  folder (/tmp filled to 100 % with 3.2 GB of pytest folders), and `NO_AT_BRIDGE=1 GTK_A11Y=none` with a private
  XDG_RUNTIME_DIR (a sandboxed GTK run started an at-spi launcher that took the live accessibility bus). In one pytest
  process the suite dies at test_touch_cancel_heals.py (already on cbee0bd): run the touch tests separately. Three
  tests fail on this laptop before and after (driver window data, recovery guard, problems report folder).
- **Not tried for real:** every pkexec step, system-wide Flatpak installs (the VM test covers them), the installed shell
  with the new tray signs, a real pen in Paint, a real sleep before an alarm, the Chromebook.
- **Battery:** nothing new runs while idle except the indexer's fanotify marks (0 CPU measured) and systemd's own
  timers for alarms; Clock and Recorder tick only while visible; the first index waits for mains power and pauses in
  Battery saver.

## Flathub apps in KiteOS's accent; Flathub in "Updates are ready" (2026-12-21, on the Chromebook: kite-shell 2.1.71, kite-storage 1.3.15, kite-system 1.5.16; not released)

The two follow-ups from 2.7.0. Owner's choices: both app families covered (portal accent and the GTK 3 theme, with a
read-only override of `~/.themes` only, not host-os); Flathub asked once a day in the existing release check.
- **libadwaita and GTK 4 apps** read `org.freedesktop.appearance accent-color` from the settings portal;
  xdg-desktop-portal-gtk 1.15.3 has none (it passes GSettings' nine names on under `org.gnome.desktop.interface`).
  kite-shell now hosts a Settings back end of its own (`kiteshell/portal.py`, bus name
  `org.freedesktop.impl.portal.desktop.kite`, `portals/kite.portal`) that answers only that key, from
  `~/.config/kite/accent-colour` (the light-base accent as #rrggbb, written by kite-accent in every mode, also with a
  theme chosen in Settings), and signals SettingChanged through a file monitor. `kiteos-portals.conf` says
  `org.freedesktop.impl.portal.Settings=kite;gtk`: xdg-desktop-portal 1.20 merges both back ends (checked on a private
  bus: merged ReadAll, ReadOne, the signal passed on, and a back end that appears after the portal is used; before the
  shell is up GTK's answers alone). The portal reads its config when it starts: an updated machine gets it at the next
  sign-in. No new process; idle cost one inotify watch.
- **GTK 3 apps** in a sandbox see neither `~/.local/share/themes` nor `/usr/share/themes` (the slot's `assets` link
  into Fluent-Light). kite-accent now mirrors the slot in use in `~/.themes/<slot>` (style sheets and index.theme hard
  linked or copied, the linked Fluent pictures copied once to `~/.themes/.kiteos-files`, relative links only;
  `mirror()`, run after a new copy and on every "unchanged" run, so an existing account gets it at its next sign-in;
  `prune` empties old mirrors like old copies). Measured here: 268 files, ~1.5 MB in the home folder, 0.18 s the first
  time, 0.02 s at each sign-in after. kite-storage's postinst adds `flatpak override --system
  --filesystem='~/.themes:ro'` once (marker `/var/lib/kite/storage/flatpak-themes-override`, so someone who takes it
  away keeps it away). GTK 3 in a sandbox takes the theme's name from the portal, so it switches with the desktop.
  Checked with bubblewrap hiding the system and data themes: GTK 3 draws a suggested button in the accent from the
  mirror alone. Not covered: the account's own gtk.css tweaks (`gtk-apps.css`), a theme chosen in Settings, Qt/KDE
  Flatpak apps.
- **Updates count:** `kite-updates-count --release` (the once-a-day unit; Battery saver and metered still skip it)
  also runs `flatpak remote-ls --system --updates --columns=ref,version,commit:f` when a Flatpak app is installed for
  everyone (a folder look first: no flatpak process otherwise) and keeps the list as a `flatpak` part of
  `/var/lib/kite/updates.json` (an error keeps the old list, marked). Every later count (apt's hooks, and kite-storage
  after each Flatpak install, update, Update all, removal and clean-up) drops what was updated or removed by comparing
  with `flatpak list --system --columns=ref,active:f`, offline (~0.1 s). The unit's limit went from 120 to 240 s
  (kite-update 110, Flathub 90 + 30). The shell counts apps and runtimes in the number and names Flathub apps after
  Debian's known ones, three names at most ("4 updates, including VS Code and GIMP."); a new Flathub commit is announced
  once (`flatpak:<ref>=<commit>`). Apps installed for one account only are not counted.
- **Tests:** tests/shell/test_flatpak_look.py (new; includes the real xdg-desktop-portal on a private bus),
  test_updates_notify.py and test_app_centre_flathub.py extended; full tests/shell run here: 3,250 passed, the two
  known failures (driver window data, problems report folder); touch tests apart, 75 passed. The VM test now checks
  the override, oneko's sandbox seeing the theme whole, the portal's accent and colour scheme, the real Flathub
  check and the offline recount. A real downgrade was not done (oneko's previous commit needs the 23.08 runtime).
- **Not tried for real:** a Flathub GTK 3 or libadwaita app on screen (nothing installed on the Chromebook), the
  shell's back end on the installed desktop, the daily unit with a real update waiting.

## KiteOS's own installer and first-start setup (2026-12-21, for KiteOS 2026.12.1: kite-shell 2.1.72; the rest is on the ISO)

Owner's idea (2026-12-21): a boot menu with Try / Install, an installer that only installs, and the account and
the rest set up at the first start "like Windows". Plan, decisions and the build contract between the parts:
[notes/own-installer-and-setup.md](notes/own-installer-and-setup.md) (section 8 is the contract; read it before
changing any part). Built on branch `wip/own-installer` (worktree `~/Project/kite-os-installer` on the
Chromebook) by three builder agents plus a clean-up agent, reviewed by an independent agent, all from one session;
the owner was asleep from the mock-ups on and asked for an unattended release.

- **Boot menu** (`live/config/bootloaders/grub-pc/grub.cfg`, checked by hook 0950): Try KiteOS (default, 5 s),
  Install KiteOS (`kite.install`), Try KiteOS (safe graphics), Utilities. One grub.cfg for UEFI and BIOS.
- **Install mode:** `kite.install` makes the live session's autostart `kite-install-auto.desktop` run
  `kite-install --fullscreen --auto`; without the word it does nothing. Try KiteOS in the installer closes it.
- **Installer app** `live/.../usr/lib/kite/installer/kite-installer` + `kiteinstaller/` (GTK 3, kiteui, the
  mock-ups' look). Talks to the back end only through `kite-install-run probe` / `run PLAN` (passphrase on stdin).
  The plan carries what the probe showed (`expect`): the back end refuses a disk that changed in between.
- **Back end** `kite-install-run` + `kiteinstall/` (stdlib Python): erase / alongside (NTFS via ntfsresize,
  ext via e2fsck + resize2fs; refusals: BitLocker, hibernated, dirty, too full, no slot, logical MBR partition)
  / choose a partition or free space; UEFI GPT (300 MiB ESP + root) or BIOS MBR; LUKS1 with the key file in the
  start-up image; then the KiteOS scripts Calamares called (bios-grub, disk-encryption, kite-drivers, kite-face,
  kite-hibernate-setup, finish-install) at the same points. A running resize is never killed (no time limit,
  stop requests wait). Log: `/var/log/kite-installer.log` (copied into the new system). `--dry-run` prints the
  commands; `tests/install-dry-run.py` uses it for the other suites. `os-prober` and `fdisk` added to the image;
  os-prober is switched on only when another system stays (menu shown 5 s).
- **EFI:** `--bootloader-id=KiteOS` (as Calamares' branding had); finish-install now ALWAYS writes
  `EFI/debian/grub.cfg` (Debian's signed GRUB reads only that), and writes the removable fallback only where
  there is none or it is ours/Debian's (Windows' is left alone).
- **First-start setup** (kite-shell 2.1.72, `/usr/lib/kite/setup/`): the back end's last step runs
  `kite-setup-apply prepare` in the new system (user `_kitesetup`, sudo rule for its helper only while
  `/var/lib/kite/setup/pending` exists, greetd's default session = `kite-setup-cage`). Pages: country, language
  and formats, keyboard (a change restarts the cage and resumes), network, updates (`kite-update`), account,
  sign-in (only with the hardware), extras (`kite-update --add`), getting ready. At the end the helper's
  `finish` puts greetd's normal file back and removes the rule and flag; the app then signs the new account in
  through greetd with the password just chosen (kitelock/greetd.py), so the login keyring is made with it.
  If that cannot happen (resumed after the account page), the login screen takes over (kite-setup-cage starts
  it when nothing is pending; until the next start it runs as `_kitesetup`). `sudo kite-setup --reset`
  prepares a computer for a new owner (accounts removed at the next start, only if name, uid and home still
  match the records).
- **Calamares is gone** from the image, its config, build.sh and the tests; user docs (INSTALL, README,
  TROUBLESHOOTING) describe the new flow.
- **Tests:** tests/test-installer.sh (back end, 68 Python tests on recorded tool output), test-installer-app.sh
  (app logic + off-screen page walks), test-setup.sh (helper against a scratch root, app walks, greetd login
  with the mock greetd); test-system/hardware/bios/howdy and test_disk_encryption read the dry run.
  `tests/vm/ci-vm-test.sh` drives the new installer and setup by OCR in every install (main, alongside a
  Windows-like disk, encrypted with hibernate/resume and Secure Boot, BIOS), and checks the second start's
  login screen. Page titles wrap: wait for a part that fits on one line.
- **Battery:** nothing new runs on an installed computer: setup runs once, its files stay inert.
- **Not tried for real:** real hardware (no install on the Chromebook or the Yoga), a real Windows on the
  alongside path (the VM uses a Windows-like NTFS disk; real Windows' BitLocker/hibernation refusals are tested
  only with recorded tool output), face/fingerprint enrolment in setup, Wi-Fi in setup (the VM is wired),
  updates and extras in setup (skipped in the VM), the installer's power menu.
- **VM test results:** CI run 50684985733 (6d7a6fa1, encrypted=true) passed every check but the first boot-menu
  read (a timing flake: the second read came after GRUB's countdown, the screen was black; the menu passed in
  runs 50673486478 and 50676996609, and the test now judges the frame that matched). Erase install 2 min,
  encrypted 2.5 min, BIOS 2 min; alongside: NTFS shrunk and consistent, Windows' file and boot manager kept,
  GRUB offers Windows, KiteOS starts into setup. A dummy Windows ESP needs `EFI/Microsoft/Boot/BCD` beside
  bootmgfw.efi, or os-prober ignores it.
- **Also fixed on the way (kite-system 1.5.17):** `flatpak list --columns=ref` prints `ID/arch/branch`
  without `app/`, so 2.7.1's Flathub count dropped every waiting update at a recount (2.7.1's own VM test
  failed on it and it was released anyway). parse_flatpak_list now files such a ref under both kinds.

## Restart and Shut down after the install did nothing (2026-12-21, for the next ISO; installer only, no kite-* package)

Found by the owner on the Fujitsu, installed with 2026.12.1: when the install had finished, the Done page's Restart,
the desktop's Restart and Shut down and the power button all did nothing. Cause: `kite-install` ran the whole
installer under `systemd-inhibit --what=idle:sleep:shutdown:handle-lid-switch:handle-power-key --mode=block`, and
logind in systemd 257 refuses Reboot and PowerOff outright under a strong `block` inhibitor, even from root and from
the process holding it (`verify_shutdown_creds` in logind-dbus.c; only `SD_LOGIND_SKIP_INHIBITORS` passes). The
installer printed the refusal on stderr only. The CI VM test never pressed Restart (it stops the VM).
- `kite-install` now holds only `idle` for the installer's life (the screen stays on).
- `kiteinstaller/backend.py` takes logind's block inhibitor (`INHIBIT_WHAT`: sleep, shutdown, lid, power key) over
  D-Bus just before `kite-install-run run` starts and closes it when the back end has ended, before the Done or
  Failed page. No logind (or an odd reply): a LOG line in the app's on-screen log (not kite-installer.log) and the
  install goes on. A stand-in back end (KITE_INSTALL_RUN) skips logind.
- A refused Restart or Shut down now says why in a dialog, with "hold the power button" as the way out. logind drops
  a closed inhibitor only after it has answered pending bus calls, so "Restart when it's done" can meet the install's
  own inhibitor: a refusal naming an inhibitor is retried once a second later before the dialog. One request at a
  time (power_busy; free again after 30 s if the computer did not go down).
- Tests: check_logic.py (held during the run, let go before on_exit, no-logind path; the retry, the dialog and the
  busy guard against a stand-in kitelock.system), test-system.sh (launcher holds idle only). The real `inhibit()` was
  tried against logind on the Fujitsu (listed, then gone on release).
- **VM test** (`restart_from_done` in tests/vm/ci-vm-test.sh): every install (main, encrypted, alongside, BIOS)
  now ends by pressing the Done page's Restart and waits up to 240 s for the kernel's "reboot: Restarting system" on
  the serial log. The live kernel gets `noeject`: the ISO is a CD there, and live-tools' shutdown hook
  (`live-medium-eject`) would wait for Enter on the console; it never asks for a USB stick, so real installs from a
  stick are not affected (a DVD gets the prompt, as it always did).
- Reaches people only with a new ISO (the installer is not in a kite-* package). Not tried: a real install and
  Restart on real hardware. Independent review: no blocker; its four small findings are fixed above.

## Desktop lessons from the phone port plan: power daemon, keep-alive API, fixes per computer (2026-12-21, kite-shell 2.1.73, kite-system 1.5.18, kite-quirks-lenovo-83cv 1.0.0, release 2026.12.4)

The owner asked for seven of the nine "Lessons for the KiteOS desktop" in the phone port plan artifact (1, 2, 5, 6,
7, 8, 9; not 3 "close the oldest paused app" or 4 "pause background apps"). Built by three parallel tracks in
worktrees, then merged, reviewed and fixed on wip/desktop-lessons. The full notes, with research, sources, costs
and what was left out, are in docs/notes/desktop-lessons-power.md, -quirks.md and -system.md; read them before
changing any of this.

- **5. One power policy daemon: kite-powerd** (kite-shell). One resident Python/GLib daemon in the session replaces
  kite-idle (swayidle), kite-idle-guard and the screen-off half of kiteshell/power.py. The idle timeline is a pure
  state machine (kiteshell/powerpolicy.py); idle comes from ext-idle-notify through ctypes (kiteshell/idlewl.py).
  Same times, idle.conf keys and Settings as before; Wayfire's own dpms timer still switches the screen off (the
  daemon only sets its time per power source). Lock before sleep: a logind `sleep` inhibitor in **delay** mode, let
  go once kite-lock has drawn (2 s limit), taken again on waking; never a block inhibitor on sleep or shutdown.
  It guards itself with kite-idle-guard's restart rules. Fixed on the way: charger pulled after a long idle now
  sleeps; Settings and power-mode changes count at once; a sleep held off by a playing player is retried every
  10 min; a computer woken without input goes back to sleep. kite-idle-sleep stays only for sessions that were
  running when kite-shell updated (their old swayidle calls it): remove it after 2027-02, with swayidle from
  kite-shell's Depends. `kite-powerd --status` shows State, OnBattery, Plan and Holders (the VM test uses it).
  Two independent reviews were fixed before release (notes: "After the independent reviews"): the daemon connects
  to the compositor before taking its bus names and never runs on without it (5 s first roundtrip); the guard is
  bound to its compositor's socket (inode + ctime) and never restarts into a new session; the newest session daemon
  takes the names over (a leftover exits 3), a daemon without Wayland never does; the before-sleep delay is released
  only for the sleep it was taken for (backstop min(InhibitDelayMaxSec − 0.5 s, 15 s)); after a crash the idle
  timeline starts fresh (never restored) and holds come back only if saved ≤ 30 s ago in the same boot (portal holds
  never); a bad holds file is deleted, never crash-looped on; the guard gives up after 8 short runs or 10 crashes an
  hour, then undims and removes the holds file; a compositor that does not answer (status 4) is retried, not counted.
- **2. One keep-alive API** on `org.kiteos.Power1` (/org/kiteos/Power1): KeepScreenOn(app_id, reason)->u,
  StayAwake, WakeAt (fires on waking if its time passed: waking a sleeping computer needs root), Release(u),
  ListHolders, Reload; properties State, Holders, OnBattery, Plan. Also `org.freedesktop.ScreenSaver`
  Inhibit/UnInhibit and an `impl.portal.Inhibit` back end (kiteos-portals.conf: Inhibit=kite-power;gtk; the
  suspend flag becomes a block-weak sleep inhibitor). Holds end with the caller's bus connection and show as logind
  idle inhibitors. Video and Camera use KeepScreenOn (their old locks are the fallback); Settings > Battery has a
  "Keeping the computer awake" card while anyone holds it. The Cast session (wireless second monitor) relies on
  the ScreenSaver and KeepScreenOn/Release names: keep them.
- **1. Line up wake-ups.** Shell: kiteshell/checkin.py, a shared wall-clock grid (15 min, 60 min in Battery
  saver) for background jobs; backup.py moved to it, every other timer audited and left (reasons in the notes).
  System: the generator /usr/lib/systemd/system-generators/kite-timers gives Debian's housekeeping timers two shared
  moments a day (10:00 + machine-id mod 360 min, and 12 h later; apt lists + upgrades at both, the rest at the day
  moment, fstrim/e2scrub on Mondays), RandomizedDelaySec=0, AccuracySec=15min. journald SyncIntervalSec=15min,
  timesyncd PollIntervalMaxSec=4h. About 6 system timer wake-ups a day → 2; timesyncd 42 → ≤ 6.
- **6. Fixes per computer as packages.** `kite-quirks` (kite-system) matches a package's `Modaliases: meta(...)`
  field (ubuntu-drivers' syntax) against the DMI and PCI modaliases; packages may only ship files in
  /usr/lib/modprobe.d or /usr/lib/udev/rules.d, and `kite-quirks mask` switches one off on a computer it is not for
  (empty same-named file in /run). First package: kite-quirks-lenovo-83cv (the woofers). kite-update offers matching
  ones as "new, for this computer" (and carries on without them if looking fails); the installer installs them from
  a pool in the ISO (build.sh puts kite-quirks-*.deb there, not in the image). The 83CV line in the quirks table
  stays as a stand-in while the package's file is absent (live USB, an update that has not brought it yet).
- **9. Graphics settings per driver.** /usr/share/kite/hardware/gpu-quirks, read by kite-gpu-quirks in kite-session
  before Wayfire starts; the session environment and ~/.config/kite/gpu-quirks.conf win. Only entry so far:
  GSK_RENDERER=cairo on display drivers with no 3D (simple-framebuffer, bochs-drm, cirrus, qxl, hyperv_drm,
  vboxvideo, ast, mgag200). Shown in the session log and Report a problem's facts.
- **7. Standard D-Bus APIs.** kiteshell/feedback.py hands KiteOS's events to feedbackd where a computer has it
  (keyboard taps and the Clock ring ask only for its quiet level; KiteOS's own sounds unchanged). The audit of direct
  hardware reads found everything with a standard service already using it. ModemManager: not installed today, so
  WWAN modems do not work; proposal for the owner: kite-drivers installs it only where a WWAN device is found.
- **8. Crash logs from the last start.** systemd-pstore on every computer (Storage=external, Unlink=yes); records
  readable by the sudo group (kite-pstore-share); ramoops loaded where chromeos_pstore made its device (it has no
  alias of its own). Report a problem has "Crash records from earlier starts"; after a panic, a notice comes up once
  at sign-in (kiteshell/crashnotice.py).
- **Cost on battery:** kite-powerd about 17 MB + its guard 5 MB (about +18 MB against sh + swayidle), 0 CPU idle,
  no wake-ups while in use; timers and timesyncd as above; everything else event-driven or one look at start.
  Measured in a headless rig, not on the device.
- **Not tried yet:** kite-powerd in a real session (sign-in, real sleep and hibernate with kite-lock, UPower, the
  lid, the backlight), the timer generator at a real start, a real kernel panic, feedbackd, the woofers from the
  package on the 83CV, an ISO install with the quirks pool, GTK 4 apps on a real no-3D adapter.

## Cast: wireless display like Windows (2026-12-21, for KiteOS 2026.12.5: kite-shell 2.1.74, kite-firewall 1.0.1)

Owner's request: "I want wireless display like in Windows". Miracast source (Wi-Fi Display), no new Debian package.
- **Facts checked on the Fujitsu (AX201, Debian 13):** `iw phy` allows managed + P2P-client/GO + P2P-device at once on
  2 channels (Wi-Fi Direct beside the normal Wi-Fi); NM 1.52.1 has `p2p-dev-wlp0s20f3`; wpa_supplicant 2.10 has
  Wi-Fi Display; a P2P find works as the normal user, no polkit prompt, Wi-Fi stays connected. Wayfire 0.9's
  `ipc-rules` has `wayfire/create-headless-output` {width, height} and `destroy-headless-output`. VA-API H.264 encode
  works on Tiger Lake but the driver refuses CBR (CQP only, likely no HuC): the engine falls back to QP 32 by itself.
- **Engine** `/usr/lib/kite/shell/kite-cast` + `kiteshell/cast/` (wfd, rtsp, media, screens, audio, awake, restore,
  p2p, engine): its own process, JSON lines with the shell (protocol in castui.py's docstring; `ready` reasons
  no-p2p/no-wifi/wifi-off/no-nm/busy). NM volatile wifi-p2p connection with `bind-activation=dbus-client` (NM drops
  the link if the engine dies), WFD IEs `00 00 06 00 90 1c 44 00 c8`. Own RTSP/WFD source on TCP 7236 (M1-M7, M16
  every 25 s, TEARDOWN with a 5 s deadline), modelled on GNOME Network Displays (read, not copied). Media:
  `wf-recorder -D -c h264_vaapi` (libx264 fallback, then 720p) writes MPEG-TS to `pipe:N` → GStreamer re-mux to
  PIDs 0x1011/0x1100 → rtpmp2tpay → udpsink. Modes: Duplicate (scaled copy of the screen), Extend (headless output
  WxH@30 right of the real screens), Second screen only (Extend, then the real screens off). Sound: a null sink as
  default while casting, its monitor captured. Keep-awake: org.freedesktop.ScreenSaver when owned (kite-powerd),
  else a Wayland idle inhibitor + logind idle lock; never a sleep or shutdown block.
- **Safety:** `$XDG_RUNTIME_DIR/kite/cast.json` is written before every change; `kite-cast --restore` (engine exit,
  shell on engine death, shell start) puts screens, sound and headless outputs back, entry by entry, and keeps an
  entry until a screen is really on; the cast screen is removed only when a real screen is on. An flock
  (`cast.lock`) keeps two engines apart. The RTSP server answers nobody before the link is up and then only the
  group's subnet on the p2p interface (SO_BINDTODEVICE). The shell SIGTERMs, then SIGKILLs, an engine that will not
  quit or stays "disconnecting" 10 s, then restores.
- **Shell:** `kiteshell/castui.py` (client, model, tray sign, `cast` action), Cast tile (only with a wifi-p2p
  device) and page in quick.py, Super+K (`binding_cast`, needs a sign-out on an updated machine: wayfire.ini is built
  at session start), Settings > Display "Wireless display" card and the cast screen named after its display.
  Icons kite-cast(-duplicate/-extend/-second)-symbolic. kite-firewall 1.0.1: p2p-* accepts TCP 7236 and DHCP/DNS.
- **Costs (Tiger Lake, % of one core, engine + wf-recorder):** 0 when not casting; still screen 4-5 %, scrolling
  worst case ~7 % (+1.5-4 % compositor). -D (every frame) costs ~3 % more than damage-only but damage-only sends a
  still display nothing. Software encode: 60-230 %, hence 720p.
- **Tests:** tests/shell/test_cast_{wfd,rtsp,media,restore,p2p,engine,ui}.py (stand-in runner: all pass; the real
  pytest runs in CI), test-firewall.sh (namespace check of the p2p rules). Integration on a private headless Wayfire:
  real shell + real engine (`KITE_CAST_TEST=p2p`, fake display on 127.0.0.1) 43/43, incl. SIGKILL mid-cast in Second
  screen only → restored + honest notification. Independent review: 2 blockers (endless Disconnect; RTSP open to any
  network while connecting) and 6 should-fix, all fixed with regression tests.
- **Not tried:** a real TV or adapter (no receiver here), real sound through PipeWire, `stop_find` after the link is
  up on real hardware, SO_BINDTODEVICE outside `lo`, the Chromebook (Gemini Lake encode). First real test: a Windows
  PC with the Wireless Display app as receiver, then a TV. `KITE_CAST_TEST=1` runs the engine with nothing real.

## Machines: containers and virtual machines in one app (2026-12-21, new extra kite-machines 1.0.0, kite-shell 2.1.75, kite-system 1.5.19, kite-storage 1.3.16; branch wip/machines, not committed, not released)

Owner's request: "one app for KiteOS" doing what Docker Desktop (containers, images, volumes) and VMware (virtual machines) do on his Windows laptop, with deep research and the implementation left to Claude. Read **docs/MACHINES.md** first: engines, layout, battery rules, package, research and what was tried.

- **Engines:**
  - Containers: rootless Podman 5.4.2 through its Docker-compatible API on `$XDG_RUNTIME_DIR/podman/podman.sock`. The docker CLI and Compose v2 reach it through a `kite-podman` docker context written by `kitemachines/dockerctx.py`.
  - VMs: libvirt 11.3 in session mode, through our user units `kite-machines-libvirtd.socket` / `.service` (trixie has no modular daemons), with QEMU 10.0, a SPICE screen (spice-gtk 0.42, `virDomainOpenGraphicsFD`), passt networking, libosinfo defaults, and OVMF + swtpm.
  - Snapshots are our own scheme (`qemu-img snapshot` + NVRAM + `virDomainSave` state): libvirt 11.3 cannot revert internal snapshots.
- **Code:**
  - The program and the page contract: `usr/lib/kite/machines/kite-machines`, `kitemachines/__init__.py`.
  - Containers half: `engine.py`, `containers.py`, `compose.py`, `ui_containers.py`, `ui_container_detail.py`, `ui_images.py`, `ui_volumes.py`, `ui_run.py`.
  - VM half: `virt.py`, `vmxml.py`, `osinfo.py`, `snapshots.py`, `vmimport.py`, `ui_vms.py`, `ui_vm_new.py`, `ui_vm_settings.py`, `console.py`, `kite-machines-save`.
  - Main session: `overview.py`, `settings.py`, `context.py`, `prefs.py`, `kite-machines-power`, the units and the maintainer scripts.
  - Built by two parallel builders, then merged and tried on a real KiteOS.
- **Registered as an extra:**
  - `kite-update` EXTRAS (kite-system), App Centre KITE_EXTRAS (kite-storage), first-start setup (kite-shell, off by default), the app icon in the KiteOS theme (`kite-icons.py`), and `build.sh` keeps it off the ISO.
  - Tests: `tests/test-machines.sh` (in `run-all.sh`) and `tests/machines/` (67 tests, sandboxed: `KITE_MACHINES_NO_ENGINES`).
- **Cost on battery:**
  - Idle: no process (two passive sockets; Podman's service leaves after 5 s, libvirtd after 120 s; keepalive pings switched off).
  - With the window open: one events stream while a containers page is shown; libvirt events on the GLib main loop; Logs and Stats only on their tab; VM thumbnails every 5 s only while a machine runs, never in Battery saver.
  - Measured only as process and wake-up counts in a VM, not on a battery.
- **Proved on a live KiteOS in VMware** (TCG only, no KVM on the Windows laptop): see MACHINES.md "What was tried".
  - The package installs: 70 packages, 506 MB.
  - The engines leave when idle.
  - `docker run` / `docker compose` / `docker build` on Podman.
  - A UEFI VM started with a port forward; its SPICE screen works on Wayfire, and a real keyboard types into it.
  - Session-end managed save, and Battery saver pause/resume through the path unit.
- **Fixed during the merge:**
  - `virt.create()` asked for KVM on a computer without it (libvirt then says "Unable to find 'efi' firmware").
  - `nftables`, `fuse-overlayfs` and `libvirt-daemon-log` added to Depends.
  - `LimitCORE=0:infinity` and a keepalive-off config for libvirtd.
  - SIGTERM with a modal dialog open.
  - Overview cards side by side.
  - The side bar's focus ring.
- **Not tried:** KVM (speed, power, halt polling), a Windows guest and virtio-win, 3D, a real USB device, a shared folder mounted in a guest, guest resize (spice-vdagent), Docker Engine as the engine, container Pause and full stats after a real sign-in (cgroup drop-in), the on-screen keyboard typing into a VM (wtype's custom keymap does not reach spice-gtk; a real keyboard does), the Chromebook.
- **Next:**
  1. Owner reviews the diff; commit on `wip/machines`.
  2. CI (`build-iso.yml` without a tag).
  3. Try it on the Fujitsu or the Yoga with KVM: a Debian and a Windows 11 install, and power with an idle guest.
  4. Release as 2026.12.6 (notes in `docs/release-notes/2026.12.6.md`).
## Advanced network settings moved into Settings > Network (2026-12-21, kite-shell 2.1.76, not released)

The owner asked for NetworkManager's connection editor ("Advanced Network
Configuration") to live in KiteOS's Wi-Fi settings rather than in Start's
"More settings" folder.

- Settings > Network has a last card, **Advanced**, with one row "Advanced
  network settings" and an **Open** button that starts `nm-connection-editor`
  (`GLib.spawn_async`, which reaps it when it closes). The card shows only when the
  editor is installed; a failure to start shows in the page's banner. The row's
  search words: advanced, network configuration, connection editor, bridge,
  bond, VLAN, static IP, MTU, MAC address, VPN.
- Start hides it: `nm-connection-editor` joins `HIDDEN_EXEC` in
  `kiteshell/start.py`. A saved arrangement drops it from its folder by itself
  (`sync_config` keeps only visible apps), so no migration; a folder left with
  one app becomes that app, as always.
- Start's search used to find the editor by "advanced network"; Start matches the query as one string
  inside the joined keywords, so `kite-settings.desktop` now carries the whole phrases "advanced network
  configuration" and "connection editor" (plus ethernet, proxy, vpn) and those words find Settings.
- Tests: `tests/shell/test_start_model.py::test_connection_editor_lives_in_settings` and
  `::test_old_editor_words_find_settings` (reads the real launcher file).
  Checked: the Start model tests (24 run without pytest, sandboxed HOME), and
  the card rendered off-screen from the repo copy. Not tried in the running
  Settings window (the app host owns `org.kiteos.Settings`, so the installed
  copy answers) or after a `kite-update`.
- Battery: nothing runs until Open is pressed; no new process, timer or watch.

## Clock and Paint look; title-bar tabs as a pill (2026-12-22, kite-shell 2.1.79, KiteOS 2026.12.10)

Owner: "please make better ui/ux for clock and paint app", then, after screenshots, "the tab on clocks looks
weird", "the toolbar in paint looks a bit blurry", "make tab more compact and rounded like one in the notes app".
- **Clock** (`kite-clock`, `clock.css`): timer ring 172 px, 5 px stroke; minutes and seconds under an hour
  (`cd.hms(always_hours=total >= 3600)`, 19 pt for an hour or more); a status line inside the ring (the ring time
  when running, "Paused", "Done"; its own overlay so the time stays centred); `.running` cards edged in the accent;
  Start and Reset the same size. Stopwatch laps: a table (Lap, Lap time, Total; SizeGroups) at most 460 px wide
  (local `Column`, narrows in a small window). World clock: a 64 px analogue face per city (white by day, dark by
  night; redrawn only when the minute changes), the sun/moon icon dropped. Dialogs: unit captions under the wheels,
  `focus_quietly` (no highlighted digits), the timer name's placeholder is the name it will get.
- **Title-bar segmented control** (shared: Clock, Screenshot, Launcher editor): a 2 px track, 26 px parts, 999 px
  corners, centred, as Notes' tools; replaces 2.1.77's full-height band (`set_centre` no longer stretches it). The
  user style sheet `gtk-apps.css` gave every title-bar button 3 px margins and won over kite-ui.css; an equally
  specific rule after it takes them off segmented-control parts (Notes still has its own USER+5 sheet).
- **Paint** (`kitepaint/ribbon.py`, `canvas.py`): every ribbon icon at its 16 px design size (`ribbon.ICON`); at 20
  and 12 px the 16 px-grid lines came out soft. The room round the picture is theme_bg x 0.94 (light) / x 0.72
  (dark) instead of a fixed cool grey; a four-layer soft shadow drawn as rings only (`PAGE_SHADOW`).
- **Rigs:** new `tests/clock-ui/run.sh` (every tab and dialog, light/dark, 400 px, 125 %, 9 checks; systemd stood in
  for; dialogs drawn off-screen because cage does not show them). Both rigs now load this checkout's gtk-apps.css.
  Paint rig: a check that every ribbon icon is 16 px (93 checks).
- **Not tried:** the installed desktop, Screenshot and Launcher editor with the new pill, the Chromebook.
  tests/shell was not run locally (no pytest here); CI's test job ran before the tag.
- **Battery:** nothing new while idle; the world faces redraw once a minute only while the page is in sight.

## X11 apps sharp at 125 %: kite-wayfire (2026-12-22, KiteOS 2026.12.11: kite-wayfire 0.9.0-5+kite1, kite-shell 2.1.80, kite-system 1.5.20)

The part left open on 2026-12-18 ("Windows on whole screen pixels"). The owner chose this route over
`xwayland-satellite` after seeing both measured.
- **Why not satellite 0.8.3:** just as sharp, but it has no drag and drop at all (upstream #133), so files could no
  longer be dragged into or between X11 apps; its clipboard gets stuck when something else sets the clipboard while an
  X11 window has the focus (#485; Super+V does that); open problems with Steam, Wine and games; +41 MB.
- **What it is:** `patches/wayfire/01-xwayland-scaling.patch`, Wayfire 0.11's `workarounds/force_xwayland_scaling`
  written anew for Debian's 0.9.0-5. The patch header says what differs from upstream's. Xwayland alone sees each
  output's size in pixels (an xdg-output manager of its own, behind a registry filter); sizes and places are converted
  in one file, `src/view/xwayland/xwayland-scaling.cpp`; apps get `Xft.dpi` = 96 x the largest scale, written before
  the app that started Xwayland is let in.
- **Public classes untouched** (two overrides of methods nodes already have), so kite-wayfire-plugins needs no rebuild
  and loads into both. A test holds that. With the option off, screenshots of an X11 window and its menus were
  pixel-identical to Debian's.
- **Three faults of 0.9 mended, with the option on or off:** an X11 app that resizes itself is fitted into the work
  area with its title bar; it no longer moves up by a title bar each time; and nothing is sent to an Xwayland that is
  going away (seen in a stress run: the whole session waited on the closed connection for good).
- **Package:** `scripts/build-patched.sh` builds it (Provides, Conflicts, Replaces wayfire); it takes about 3 minutes
  on 14 cores. `kite-update`: `TAKES_PLACE_OF`, so a computer with Debian's gets it on the second pass, after
  kite-update has updated itself; kite-shell therefore only Recommends it. The ISO's list names it.
- **Going back:** an update now also keeps the Debian package whose place a kite-* one takes (`undo.json`: `debian`),
  and `--previous` puts it back, offline too. Without that the new compositor would have stayed.
- **Debian updates Wayfire:** the build stops on purpose (pinned version); check the patch, raise the version there.
- **Checks:** `tests/x11/check.py` in the desktop rig (its header says how), 25 of 25 with the real package: sharp at
  100, 125, 150 and 200 % (every pixel of a one-pixel checkerboard pure; 0 % before), text size on ten cold starts,
  too-tall windows, size kept when the scale changes (also covered and drawing), apps that resize themselves, full
  screen, menus, clipboard both ways up to 1.5 MB, dragging. By hand: two screens with different scales, a turned
  screen, moving between them, "Not responding", ONLYOFFICE, Cloud Tunnel Manager. Install test in a clean Debian 13
  46 of 46, system tests 467 of 467, the other suites green, in a debian:trixie container.
- **Independent review** (2026-12-22): eight findings, all fixed; the size ones have tests that fail on the version
  before. Not testable in the rig: a real screen that is unplugged and comes back (preserve-output leaves headless
  screens alone); by reading, the window now waits unchanged until it has a screen again.
- **Stress**, built with AddressSanitizer: 48 screens plugged in, 83 scale changes, 35 switches of the option and 73
  windows at random in 75 s, no memory fault. With Xwayland killed at random as well Wayfire ends in
  `wl_event_loop_dispatch`; Debian's does so at the same step of the same sequence, so it is wlroots' or Wayfire
  0.9's own. Not looked into further. Switching off the rig's only screen ends both versions as well.
- **Known:** 175 % on 1920 x 1080 and 125 % on 1366 x 768 stay soft, as for Wayland apps (the scale does not divide the
  screen). The pointer over X11 apps is as before (apps load it at 24). GTK 3 apps under X11 scale their text, not
  their spacing (GTK's way). Avalonia apps open at 100 % and correct themselves within about 0.3 s, so a dialog
  opened in that moment sits a little off-centre. Dragging from an X11 app into a Wayland one does not work, with
  Debian's Wayfire either (wlroots 0.18).
- **Not tried:** any real computer (graphics chips, power, a real second screen, touch and pen in X11 apps), Steam,
  Wine, Java, a real `kite-update` from a release, the ISO.
- **Battery:** no new process, timer or wake-up. X11 apps draw 1.56 times the pixels at 125 %, as Wayland apps do;
  the compositor no longer enlarges them. Not measured on a battery.

## From the login page to the desktop and back without a black screen (2026-12-22, KiteOS 2026.12.11: kite-wayfire-plugins 0.5.40, kite-wayfire 0.9.0-5+kite1, kite-cage 0.2.0-2+kite1, kite-shell 2.1.80, kite-system 1.5.20)

Owner: "I want transition between login page and desktop smooth, make sure desktop is render correctly before login
page dismiss. put some loading while waiting. do the same for login/logout, lock/unlock".
- **Before, filmed from outside a virtual machine** (KVM, virtio-gpu, drawing by the processor): signing in was a
  flash of cage's error text, then 5.2 s of black, then the wallpaper, then the icons; signing out 1.0 s of black.
  **Now:** no black frame either way; the page turns into "Welcome" with a spinner, which fades (250 ms) into the
  finished desktop 1.6 s after Enter, 3.0 s the first time after a start (5.5 s before, first time; the parts of the
  shell that cannot be seen now start after the desktop is shown). Signing out fades into "Signing out" and that into the login page. What is left: a
  frame or two of one colour when the console has the screen (below), more when signing in than when signing out.
- **The picture** is made by the login page (`kitelock/cover.py`) from its own widgets, one file per screen size in
  `/var/cache/kite-cover` (format: `kite-cover-file.h`; about 4 bytes a pixel, written again only when the person, the
  background or the screen changed). Everyone who has the screen in turn shows the same file at the same place, the
  spinner counted on the same clock:
  1. the login page itself (kite-greeter, `leave()`), 2. **kite-splash** in the console's framebuffer while no
  compositor runs, 3. **kite-wayfire**'s first commit (`patches/wayfire/02-first-frame.patch`: wlroots puts an empty
  black buffer there), 4. the plug-in **kite-cover**, until the shell says the desktop is drawn
  (`kiteshell/cover.py`: two frames each of the wallpaper, the taskbar and the icons; 2.5 s at most after they are
  started). The other way: plug-in, kite-splash (started by the session with
  its own words right before it ends, under the user's service manager, then again by `kite-greeter-cage`), **kite-cage**
  (`patches/cage/01-kite-cover.patch`) until the login page has drawn.
- **Why the console comes in between:** logind and greetd set the terminal back to text when a session's compositor
  goes, and Debian's kernel clears it then. Nobody can hold the screen through that. kite-splash repaints within
  5 ms; and `kite-greeter-cage` sets that console's black to the picture's average colour (`tone`), so the frame in
  between is a soft grey. `_greetd` is in the group video for `/dev/fb0` (postinst).
- **Lock and unlock:** kite-lock asks the plug-in to hold the screen as it is, locks (or unlocks) under it and has it
  fade (200 and 220 ms). "Locked and covered" is told only once the plug-in says nothing is over the lock screen any
  more. Before sleep nothing is held at all (`KITE_LOCK_AT_ONCE`, set by kite-powerd): the lock screen has to be what
  the computer sleeps and wakes with.
- **Nothing can stay covered:** every cover has a limit in the plug-in itself (12 s at the start, 8 s signing out,
  2.3 s locking, 1.5 s unlocking, 20 s whatever is asked) after which it goes, also when the program that asked for it
  has died; the pointer, hidden meanwhile, comes back with it. It is only drawn: input, windows and the lock are what they are without it. Without the plug-in, the files,
  kite-cage or kite-wayfire each step is skipped and looks as it did before.
- **Whose picture:** `/var/cache/kite-cover/person`. When that account is gone, kite-greeter-cage throws the pictures
  away; a computer set up for a new owner loses them in `kite-setup-apply cleanup`.
- **In software** (virtual machines without 3D) nothing waited for a frame to be finished, so half-drawn ones went to
  the screen and stayed there, also before this: `patches/wayfire/03-software-frames.patch` waits, with llvmpipe and
  softpipe only. Ten changes of the screen compared with what the compositor drew: up to 134,500 wrong pixels in five of
  ten with Debian's Wayfire, none in ten with ours.
- **The image nearly got seatd:** libseat1 depends on `seatd | logind`, and apt took the first when it met kite-wayfire
  before anything that brings logind. A second seat manager would always have run and given the compositor the screen;
  the CI VM test saw it by the live session's type ("tty"). `libpam-systemd` is in kite-base.list.chroot now, and both the
  system tests and the VM test look for seatd. Computers that update have logind already.
- **Reviewed** by a second agent that had not written it: six findings, all mended (the pointer hidden for good after a
  cover that nobody took away; the desktop on the screen of a sleeping computer; the previous owner's name after a
  reset; ten wake-ups a second for a cover on a screen that is off; the login page trying an unreadable background again
  and again; "Welcome" at double size across two screens).
- **Battery:** nothing runs except during these seconds. Then: the spinner's 44 x 44 pixels 30 times a second (the
  desktop behind an opaque cover is not drawn again for it), and a check of eight pixels every 5 ms by kite-splash (0.1 s of
  processor time in 5 s).
- cage's messages go to the journal now (`journalctl -t kite-greeter`), not onto the console.
- **Not covered:** a panel mounted sideways (its console has the unturned size, so kite-splash finds no file and does
  nothing) and, probably, two monitors of different sizes, where the console has the smaller size.
- **Kernel trap (Linux 6.12):** a write of exactly one whole row into `/dev/fb0` never reaches the screen; kite-splash
  writes many rows at a time and its test guards that.
- **Checks:** tests/shell/test_cover.py, the meson tests cover-state and kite-splash-draw; kite-cage compared pixel by
  pixel at five scales, turned, with one and two screens; films of every transition.
  Not tried on a real computer: the Fujitsu first.

## A new icon set: Depth (2026-12-22, for KiteOS 2026.12.11: kite-shell 2.1.80, kite-notes 1.1.1, kite-machines 1.0.1, kite-phone 1.3.22, kite-qt-style 1.0.1)

**Superseded on 2026-12-23 by Petal** (see "The coloured icons: Petal"): the look below is gone; the names, the fitting to pixels and the packaging still hold.

Owner: "lets redefine kite os whole icon, I want it look more professional and sharp like windows". Three directions were
drawn for 16 icons (A Depth, B Plate, C Facet) and compared at 100 % and 125 %, light and dark; he chose **A Depth**.
- **The look:** the real object seen from the front, in layers; light from above with a fine rim on top; what lies behind is
  darker (it was paler); a shadow only where one part covers another (there was a white gap, and a grey shadow under every
  icon); corners 3 to 4 of 48 units, square line ends. All artwork is KiteOS's own; nothing was copied or traced.
- **Drawn anew:** KiteOS's apps, every folder (a small coloured object on its front), the file types (a small picture, or a
  coloured label with a word: PDF, JSON, PY), many devices, emblems, and the speaker, battery, bell, sun, gear and refresh
  symbols. The other drawings (more app kinds, Settings pages, other makers' apps) keep their composition and get the new
  finish through the shared `front()`, `behind()`, `gap()` and `white()`.
- **Names:** all 1,852 of before are still there (compared list by list) and there are 3,140 now: 868 coloured drawings, 536
  symbols and 1,736 second names. See "Completed and audited" below.
- **Sharpness is worked out** (`hinted()` in artwork/icons/kite-icons.py): straight edges, tops of curves and circles go to
  whole pixels, lines are never under one. Once for 16 px (`16x16/`), once for 24 (`scalable/`, exact at 24, 48, 96) and, for
  apps, once for the 42 px at which Start draws them (`42x42/`; a test compares it with start.py's APP_ICON).
  Symbols of the tray (18 px) and of Settings' rows (20 px) have their own too (`18x18/`, `20x20/`): scaled from 16 they
  were soft. In index.theme these folders are `Fixed` and come first; `@2x` folders (links) serve 125 and 150 %, which GTK
  draws at scale 2. Symbols keep fills of one colour.
- **Committed copy and package:** the committed theme holds each fitted drawing under its own name only; build-packages.sh
  adds the links (other names, `@2x`). **Eight names differ only in capitals** (Nextcloud, OneDriveGUI, WeChat, Zoom, GIMP,
  Tweaks, Thunderbird, VLC): a Windows checkout holds one file of each pair, and `git add` there keeps the other one as it
  was. Commit the theme from Linux, or put the list a Linux run gives into the index (`git update-index --index-info`), and
  check that `git ls-files` lists 1,671 under scalable/apps.
- **Dark mode:** KiteOS's icons no longer go through kitedarkicons.py's filter (VERSION 7, `X-Kite-Dark=ready`); icons apps
  bring themselves still do, and so does another icon pack.
- **Extras:** `kite-icons.py packages --extras` writes 23 line symbols of kite-notes, kite-machines, kite-phone and hicolor; their
  solid ones are still drawn by hand. The tick and dash of check boxes have square ends. Qt: 682 links (was 605; icons.py only
  learnt to skip the fitted folders; five names are a coloured picture now instead of a symbol).
- **Footprint:** the theme takes 13.1 MB on disk (was 3.9: 3,084 small files of which each fills at least 4 KB; 3.8 MB of SVG;
  Start's own size is 2.4 MB of it), the kite-shell package is 272 KB more to download (4.00 MB, was 3.73); the dark-mode
  copy in each user's cache was 0.9 MB when last measured, before the additions (was 3.9).
- **Battery:** nothing runs. Icons are drawn once per size and kept, as before; not measured on the N4020.
- **Checked:** see "Checked for the release" at the end of this section.
- **At the update:** an open session shows the new icons after signing out and in.

**Completed and audited (the same day).** Owner: "tambahkan icon2 3rd party apps, lengkapi icon2 lain gunakan icon library
windows untuk melihat apa yang kurang", then, with Windows' Change Icon window (SHELL32.dll): "there is so many icon in here,
please complete that in kite os", then "do icon audit and fix, some icon just looks weird".
- **What was missing** was found by name only: Microsoft's published lists of symbols and stock icons, Flathub's popular and
  trending apps, Adwaita's symbols, shared-mime-info's types, and what that window shows. No picture of anyone's was opened as a
  source or traced. Added: 152 coloured drawings of KiteOS's own (36 folders, 26 devices, 35 file types, 12 emblems, and 43
  everyday things and kinds of app such as a car, a gift, a globe, chess), 147 for other makers' apps, 194 symbols (every one
  Adwaita has but its mirror images for right-to-left text). 29 lesser-known apps of Flathub's popular and trending lists still show their own icon.
- **Other makers' apps:** the subject and the colours of the app, not its logo redrawn; where a first drawing had come out as
  the logo it was replaced (Surfshark, RStudio, Adobe Reader, Scratch). Long-standing ones (Firefox, Brave, WhatsApp) keep
  the shape people look for, drawn by KiteOS.
- **Files > Properties > Customise > Change icon**, and the launcher editor's: the whole library now (858 pictures), folders
  first, or apps first for a launcher; it was one kind only. The search goes by every name a picture has ("game" finds the
  controller). The window opens with the first 48 and fills by rows while idle: 0.19 s to open and 1.0 s for all in the rig
  at 125 %; not measured on the N4020. The icon in use now comes first and is chosen.
- **The audit:** every coloured drawing at 120, 72, 24 and 16 px and every symbol at 48 and 16. The main fault was in
  `hinted()`: each edge was rounded by itself, so equal bars, keys and dots came out unequal (the nine dots of Start too).
  Now equal shapes in one drawing step stay equal and evenly spaced (`_alike`, `_row`), slanted parts move as a whole, and
  clouds are one line. All tiles have one size. About 80 drawings were made anew or corrected: globe, pipette, stopwatch,
  turning arrows, question mark, capital A, telephone, Wi-Fi, blocks, piano, projector, pen, tornado and others.
- **To know when drawing:** a slanted or free-form sign wants `free=True`; use `turning()`, `cloud()`, `question()`, `bolt()`,
  `letter_a()`, `globe()` and `globe_lines()` rather than drawing those again; a row of equal things belongs in one shape.
- **Checked for the release**, on a tree exported through git: the parts of tests/run-all.sh in a clean Debian 13 with the
  release build's own test tools: lint, system 458, hardware 176, bios 46, graphics 188, howdy 32, storage 42, flavour 23,
  firewall 28, notes 12, machines 15, installer 77, installer-app 26, setup 5, the package build, and tests/shell in six parts:
  3,550 passed; one, test_powerd_bus's screensaver test, failed with everything running at once and passed in three runs alone.
  The display tests ran in the rig. New tests: no symbol left to Adwaita, file types that must have a picture, the size of the
  library, the picker, Start's size, equal parts stay equal.
  - GTK was asked for all 3,140 names at 16, 18, 20, 24, 32, 42 and 48 px, at scales 1 and 2, in the normal look and in high
    contrast (43,960 answers each): none missing, none from another theme; every symbol takes the colour of the text.
  - The four sides of every drawing at its own size and at 48: none lies between pixels, but for symbols that are faint on
    purpose (weak signal) or curved there.
  - Pictures from the rig: Files with 40 kinds of file, Settings, the picker, Quick settings, Start; light, dark and high
    contrast at 100 or 125 %. Qt 5 and Qt 6 windows with kite-qt-style 1.0.1: no name missing in light, dark or high contrast.
- **What stays a little soft:** at 125 and 150 % GTK draws at twice the size and the compositor shrinks the window, so no icon
  can be exact there; at 100 % app icons at 32 and 36 px (the dock, an open folder in Start, a taskbar of another height).
- **Not tried:** a real screen (the Fujitsu, the Chromebook), how fast the picker fills on the N4020, the installer's pictures, a
  KDE app, Enter in the picker's search by a real key (the rig's stand-in keyboard does not deliver it; by signal it works).

## Task view as GNOME's overview (2026-12-22, for KiteOS 2026.12.11: kite-wayfire-plugins 0.5.40, kite-shell 2.1.80)

Owner: "please do research how gnome task viewer look and behave, please implement the same to our task viewer"; then "make
sure close button always show on touch" and "dont forget the audit the trasition". What GNOME 48 to 50 does, with its numbers,
and what KiteOS took, changed and left: `docs/notes/gnome-task-view.md` (behaviour only; no code or picture of GNOME's was used).
- **The look:** the desktop shrinks into a card with round corners, the next desktops look in at both sides, the windows lie on
  it by size and never overlap, with their app's icon at the foot; name and close button under the pointer. Search field on
  top, thumbnails of the desktops under it once two are in use, KiteOS's taskbar or dock below instead of GNOME's dash.
- **How it moves:** one movement from the desktop and back, followed 1:1 by three fingers on the touchpad (up; sideways for
  desktops), a finger from the bottom edge, and a finger or two sideways on the card; it can be turned round at any moment.
- **Opened by** Super+W, now also Super+Tab, the taskbar's button, three fingers up, a finger from the bottom edge. The Windows
  key stays Start's. Keys inside: arrows, Tab, Enter, Delete, Page Up and Down, Home and End, Escape; typing searches, and
  Enter without a match takes the words to Start.
- **Desktops are dynamic** (new): one empty at the end, always, nine at most; an empty one goes when it is left; one with a name
  stays. Drop a window on a thumbnail, on the desktop at the side, between two thumbnails (a new desktop there) or on
  another screen. All screens change desktop together.
- **Different from before, on purpose:** a click on a thumbnail goes to that desktop and stays in Task view (a click on its card
  or on the current thumbnail opens it), as in GNOME; Super+Tab is new; the row of thumbnails is at the top; there is no
  "New desktop" button (the empty one is it). Kept: names (right click, or hold a finger on the thumbnail) and the taskbar's
  menu of desktops.
- **Two halves:** the plug-in `kite-overview` (new; `compositor/kite-wayfire/README.md`) draws and moves everything; the shell
  (`kiteshell/taskview.py`) has the search field, the keys and the names. IPC calls and events: the top of
  `kite-overview.cpp`. `kite-scale-titles` and the drop zones are gone. Wayfire's own `scale` stays in the list of plug-ins
  as a fallback, for a compositor still running from before an update.
- **At the update:** the whole of it is there after signing out and in.
- **Search** goes by the title and the app's own name; the old one also looked into the ids, where "te" is in every "kite-...".
- **Battery:** nothing runs while it is shut: no timer, one comparison per touchpad swipe or touch, one look at the list of
  windows when one opens, closes or changes desktop. Counted in the rig (compositor's frame hooks and processor time, 4 s
  each): shut, and open and still: 0.0 frames and 0.0 wake-ups a second, 0.0 % processor when open. A window that keeps drawing (60 frames a second)
  goes on drawing while Task view is up; in Battery saver it rests and draws 4 times a second. The movements are shorter
  steps at the screen's own rate; Reduce motion has none. Not measured on the N4020 or any real graphics chip.
- **Transitions audited** frame by frame, 24 times slower (`KITE_OVERVIEW_SLOW=24` in the compositor's environment): open, close,
  slide, thumbnails coming, a window closing, choosing one, the gesture, pick-up and drop, light and dark, Reduce motion.
  Steps are even; the first and last frame are the desktop itself (52 and 21 pixels of 2 million differ at 125 %). Mended on
  the way: soft first and last frames, a window that jumped when another program moved it, a window that flew over the
  neighbour before it landed on a thumbnail, the blue frame showing over the card's edge before its thumbnail.
- **Reviewed** by a second agent that had not written it: one blocker (a screen plugged in put all windows on one desktop and lost
  the desktops' names) and seven lesser faults, all mended; then random use for 10 x 20 s under AddressSanitizer, with screens
  plugged and pulled, without a report.
- **Reviewed a second time** on the finished code, by an agent that built it with ASan and UBSan and had some 13,000 random
  actions done to it: three ways to end the session or lose keys, and five lesser faults, all mended on main:
  a place in the row of desktops kept while the row changed (a finger held on the last thumbnail, a window dropped at the
  end, as desktops left); the keyboard stayed with the window under the picture until the search field was there; a screen
  plugged in while Task view was open came up on another desktop; the pictures' memory limit did not limit; one stale
  frame at the end with Reduce motion; a touchpad swipe whose end never came. And one that was in earlier releases too:
  **a screen unplugged during a desktop's slide ended the session** (kite-place kept the freed screen on a list). Its
  scripts replay each case (`target.py hold|stale|nokeys|plugin-screen|place`); they were run again on the fixed code,
  with new random seeds, without a report.
- **Checked** in the rig on `kite-wayfire` 0.9.0-5+kite1, with the new icons and kite-cover, all of it once more on the finished
  code: no window, 1, 2, 5, 12 and 40; 100, 125, 150, 175 and 200 %; light and dark; touch, mouse, keys, touchpad swipes sent by a test plug-in; X11 windows, minimised and
  full-screen ones, hidden taskbar, tablet layout; two and three screens, plugged, pulled and pulled in the middle of a
  movement or a drag; locking while it is open. Meson tests 20 of 20 (`overview-layout`, `overview-rules` are new);
  tests/shell: 3,583 passed, 138 skipped (they want a display or a library).
- **Not tried:** any real computer: a real touchpad and touch screen, the pen, a real second screen, speed on the N4020 (the
  pictures of up to 96 MB of windows are the first thing to look at there), kite-update from a release.
- **Done in 2026.12.13:** `kite-gestures.service` (root, reads the touchpad a second time) has nothing left to do in this
  session now that the plug-ins read up, down and sideways themselves: a small saving on battery if it is taken out; wlroots 0.18 stops with an assertion when a *virtual* screen is switched off and on again
  (`wlr-randr --off`, then `--on`; it does so without this plug-in too, real screens were not seen to do it).

## KiteOS 2026.12.11: what to try first on a real computer (2026-12-22)

Everything in it was built and tried in containers and virtual machines only (drawing by the processor, no real touchpad,
touch screen, pen, second screen or graphics chip). On the Fujitsu, before the others:
1. Update, restart, sign in: "Welcome" until the desktop is there; no black screen (one short one is possible at the very
   first sign-out after the update, before the console knows the picture's colour). If the screen stays covered for 12 s and
   then shows the desktop, look for `kiteshell.cover` in `~/.local/state/kite/session.log`.
2. Lock, unlock, close the lid and open it again: the lock screen is what shows on waking.
3. Task view with three fingers up, down and sideways, slowly and quickly; with a finger on the screen; with a second screen,
   and that one unplugged while it is open.
4. ONLYOFFICE and Cloud Tunnel Manager at 125 %; dragging a file into one.
5. Battery with nothing going on: the numbers should be what they were (`powertop`, the compositor at rest).
If something is badly wrong: Settings > Troubleshoot > Go back to the previous version (rehearsed: it puts Debian's wayfire and
cage back too, without the internet), or Ctrl+Alt+Delete.

## The stick's "Verify integrity" failed on every good stick (2026-12-23, for the next release)

- **Fault:** Utilities... > Verify integrity of the boot medium ended in "Verification failed" and a bare prompt, on every KiteOS
  ISO with the BIOS boot loader. live-build writes `sha256sum.txt` before it makes the ISO; xorriso then notes in
  `boot/grub/grub_eltorito` where on the disc it is, so that file no longer matched. live-build leaves such files off the
  list, but only under their old names (`isolinux.bin`, `stage2_eltorito`).
- **Mended in the build:** `scripts/iso-checksums.py`, called by `build.sh` on the finished ISO, puts the right checksum in the
  wrong one's place (same length, nothing moves) and then checks every file by the list. Any other difference stops the build.
  About 13 s on the ISO of 2026.12.11.
- **Only on a new ISO.** Nothing on installed computers has this fault, so there is no package to update; sticks made from
  2026.12.11 and before keep it (harmless: the menu's other entries do not check).
- **Checked:** on the released 2026.12.11 ISO, 598 of 599 files match and the start-up check fails; on a corrected copy all 599
  match, 64 bytes differ from the release, and the start-up check says "Verification successfull" (live-boot's spelling). Both
  started in QEMU with the menu entry's own kernel line. Tests: `tests/test-bios.sh` makes a small ISO (xorriso is new on the
  CI test job's list). A whole ISO built on GitHub with the new step (run 51154374683): 599 files as listed, VM test 109 passed, 0 failed.
- **Rufus:** its "ISO image" mode copies the files to a FAT32 stick and changes "KiteOS" to the stick's label "KITEOS" in
  `grub.cfg` (only the live account's full name), so the check still fails on such a stick. INSTALL.md now says to use DD mode.

## The pen in Task view; the pen dot checked beside the new desktop (2026-12-23, for KiteOS 2026.12.12: kite-wayfire-plugins 0.5.41)

- **The dot itself needed nothing.** The released 2026.12.11 session at 125 % with a simulated pen: the dot over text, in Task
  view, after it, and after kite-cover's picture; nothing drawn over the cover; the I-beam back with the mouse each time.
- **Fault found and mended: a tap of the pen did nothing in Task view.** Wayfire gives a pen to apps only. kite-overview takes
  the tip itself now, as a finger (compositor/kite-wayfire/README.md, "A dot for the pen").
- **Checked** on 0.5.41 beside the released 0.5.40 with the same script: tap on two windows, a sideways pull, hold and drag to
  the next desktop. Pen: 0 of 4 before, 4 of 4 now. Finger (sent by a throwaway plug-in: `stipc` cannot move a finger
  that Task view has taken) and mouse: the same before and after, two fingers at once included. Also the pen down while
  Task view opens or closes, and a pen lost in the middle of a tap.
- **Battery:** shut, one comparison per pen event; nothing without a pen.
- **Done in 2026.12.13:** the pen on kite-decor's title bars, Alt+Tab's card and the taskbar's previews (the same limit of Wayfire).
- **Not tried:** a real pen. When testing with `stipc`, send proximity in and out in pairs: two "in" leave the mouse without
  hover for the rest of the session (Wayfire counts them), which looks like a fault and is not one.

## Symbols: Windows' own, from Fluent System Icons (2026-12-23, for KiteOS 2026.12.12: kite-shell 2.1.81, kite-notes 1.1.2, kite-machines 1.0.2, kite-phone 1.3.23, kite-qt-style 1.0.2)

Owner: "the kite icons is looks good now, but the symbol (b/w icon) is still off, the approach is use all windows symbol for kite
os". This ends "all artwork is KiteOS's own" for the one-colour icons only; the coloured set (Depth) is as it was, byte for
byte (3,699 drawings and names compared before and after).
- **Source and licence:** Microsoft's Fluent System Icons, https://github.com/microsoft/fluentui-system-icons, MIT ("Copyright
  (c) 2020 Microsoft Corporation"), **version 1.1.348**, as Microsoft's npm package `@fluentui/svg-icons` has it (sha256 480f00b8...,
  checked by the import). Windows' fonts (Segoe Fluent Icons, Segoe MDL2 Assets) may not be passed on: not used, not opened, not
  traced. The licence goes with the pictures: `KiteOS/LICENSE` in the theme and `LICENSE` in the icon folders of Notes, Machines, Phone.
- **How it is built** (all in `artwork/icons`): `symbols.py` has a line for each drawing with every KiteOS name it stands for;
  `fluent-import.py svg-icons-1.1.348.tgz` takes what is named there out of the package, unchanged, into `fluent/icons.json`
  (474 icons, 0.5 MB; `--url` prints where the file is); `kite-icons.py` makes the theme and, with `--extras`, the symbols of the other
  packages. Building needs neither the import nor the internet. A new symbol: a line in symbols.py, the import if it is a new
  Fluent icon, then both commands and `coverage.py`.
- **Names:** all 803 are there, and 7 new ones (`kite-osk-*`, `kite-text-size`): 572 drawings, of which 471 are Fluent icons as they are
  and 101 drawn. Many names that shared a picture have their own now (reply, rename, print, call, export, a missing cable, ...).
- **Two forms of a symbol.** Fluent's lines are 1 px, but half of its 16 px drawings have one in the middle of the icon, on two half
  pixels: right on a screen at 125 % and more (GTK draws those at scale 2), grey at 100 %. So scale 2 gets Microsoft's drawing
  untouched (`symbolic/`, `symbolic-20@2x/`), and 100 % one that `hinted()` moved onto the pixels (`symbolic-16/`, `symbolic-20/`).
  Every fitted one was looked at beside the original; 23 lost their shape and stay as drawn (`FREE`). `symbolic-24/` is as drawn.
  97 icons have no drawing for 16 px in Fluent (Wi-Fi, battery, power, eraser, ...): those are the 20 px one fitted to 16.
- **Tray: 20 px, was 18** (STATUS_ICON). Fluent draws Wi-Fi and battery for 20 and 24 only; at 18 every line had to be moved, and
  18 x 1.25 is not a whole number. Compared on the taskbar at 100 and 125 % with 16 px, which looks small beside the clock. A taller
  taskbar, the keyboard's button and the keys take the nearest of 16, 20, 24, 32, 40, 48 (`kiteshell/symbolsize.py`); the power
  menu's tiles are 24 (28).
- **Drawn, 101** (`DRAWN` in symbols.py). Owner: "if the symbol kite os have now not available in windows, please generate one in same
  theme as others". So nothing was dropped or given an icon that only comes near. They are made of Fluent's own parts where there are
  any (its badge with a cross, padlock, warning triangle, eyes, signal bars), otherwise of lines as Fluent's: 1 px (1.5 at 24), round
  ends, corners of 2 to 2.5, the same margins. None needs a Filled form: the states that have one (in use, chosen, Caps Lock) are Fluent's.
  - Network: Wi-Fi none, weak, ok, good, not connected; cable, no cable, connecting; workgroup, modem, switch, NFC, radio mast; mobile
    signal none to good, 2G, E, G, H; SIM missing, SIM locked.
  - Sound, power, screen: volume low and medium; no battery; Thunderbolt connecting; brightness auto; night light; Auto layout; rotation locked;
    tablet the three other ways up; flight mode off; Duplicate, Extend, Second screen only; screen saver; the tray.
  - Devices: computer, mouse, touchpad (and off), keyboard light, drawing tablet, webcam, scanner, projector, printer problem, printer warning,
    3D printer, sound card, music player, game console, stacked drives, SD card, cassette, smart card, UPS, power strip, colorimeter.
  - Files, Paint, Preview: file extensions, template, two pages, the dot of a menu's choice, text selection and its two handles, play in order;
    natural pencil, curve, rectangle, block arrow. Machines: container, virtual machine.
  - Weather, places, others: tornado, sunrise, sunset, hospital, podcast, dice, the kite; 18 faces.
- **Meanings checked** against the words beside each symbol in the code: Personalise and Settings > Appearance have Windows' brush, Do not
  disturb the bell with "zz", Notes' Export the export sign, Machines' Open screen a screen, Text size its own name.
- **Drawn in code, changed:** the on-screen keyboard's Shift, Caps Lock, Backspace, Enter and split/join pictures are theme symbols now
  (`oskview.py`), kept as pictures, so a key press draws no path; the tick and dash of tick boxes (`ui/assets/kite-check*.svg`, `kite-dash*.svg`).
- **Drawn in code, left:** the title bar's buttons in kite-decor, and the cross in Task view and the taskbar's previews (they are
  Windows 11's 10 px glyphs already, and a change needs a compositor build); the Back bubble's arrow, the round tick of touch
  selection, Qt's chevrons, tick, plus and minus (same shapes, round ends); the default account picture; the phone key editor's arrows.
- **Coloured tiles** (Settings' pages, some apps) still show 53 of the old line drawings in white: they are part of the coloured set.
  They are what is left of the old symbols in kite-icons.py (`sign()`).
- **Qt:** kite-qt-style's name theme has a second folder, for 16 px at 100 %, with links to the fitted forms (`icons.py`).
- **Footprint:** the theme takes 16.9 MB on disk (was 13.1; small files of which each fills 4 KB), the kite-shell package is about
  140 KB more to download (4.14 MB).
- **Battery:** nothing runs. Symbols are drawn once per size and colour and kept, as before. Not measured on the N4020.
- **Eight names that differ only in capitals** are all coloured ones (scalable/apps), which this change does not touch; `git ls-files`
  must still say 1,671 there.
- **Checked in the rig:** GTK 3 asked for all 810 names at 16, 20, 24, 32 and 48 px at scales 1 and 2 (8,100 answers): none missing,
  none from another theme, every one takes the text's colour. Pictures of the taskbar, Quick settings, Settings, Files, Paint, the power
  menu and the on-screen keyboard, light at 100 % and dark at 125 %, Settings, Files and Paint in high contrast too. Every
  drawing was looked at as pixels at 16, 20 and 24 px and as a 125 % screen shows it.
  tests/shell in six parts: 3,573 passed, 159 skipped (they want a display or a library), and those for the display in the rig; the
  parts for system, machines, setup and installer app, and the package build. (Notes' three PDF tests fail there without this change
  too: the container has no PDF library.)
- **Not tried:** a real screen; GTK 4 and Qt apps on screen (the container has neither; both draw the same files, GTK 4 as before
  from `symbolic/`; the Qt links are tested); the build of kite-qt-style; the installer's pages; the lock and login screens' keyboard; the
  ISO; `kite-update` from a release. At the update an open session shows the new symbols after signing out and in.
- **Another icon pack** (found at the merge): Settings > Appearance offers Adwaita, which has no `kite-osk-*`: Shift, Backspace and
  Enter would have been blank, on the lock screen too, now that they come from the theme. They are in hicolor as well
  (symbols.py, `hicolor/`), where every pack ends, with a test.
- **To look at on the Fujitsu first:** the tray at 125 %, Quick settings, Files' toolbar, and the size of the tray's icons.

## "Update all" takes away only its own leftovers (2026-12-23, for KiteOS 2026.12.13: kite-storage 1.3.17)

- **Was:** `kite-storage update` ended with a bare `apt-get autoremove --purge`, so it also took packages nothing had needed long
  before, with their settings (an autoremove took cryptsetup away on 2026-12-13); `kite-storage remove` ran a bare autoremove too.
- **Now:** it lists what apt calls unneeded before the change and gives those names to the autoremove after it as
  `APT::NeverAutoRemove`, so apt keeps them and what they need. No `--purge`. A clean-up that fails is a warning, and what it could not
  remove is marked automatic again (apt drops that mark first). If apt cannot say what was unneeded, nothing is removed.
- **Old kernels** are the exception: "Update all" still purges them, because nothing else does (60kite-updates turns it off for the
  automatic updates). apt keeps the running and the newest ones out of its list.
- **Stays for good unless someone runs `sudo apt autoremove`:** leftovers of an interrupted update or of kite-update. Details names them.
- **Checked** with real apt and dpkg, small packages, and Debian's own kernels 6.12.118, 121 and 122: the old one went, the two
  newest stayed; the old script also purged perl and cowsay there. **Not tried:** App Centre's window, an external disk, a real computer.

## kite-gestures.service is gone (2026-12-23, for KiteOS 2026.12.13: kite-shell 2.1.82)

- **Why:** `kite-overview` and `vswipe` read the touchpad's swipes since 2026.12.11, and the shell dropped all the service sent.
  `kiteshell/gestures.py` has only the touch screen's edge swipes now.
- **At the update** its link goes, but a running one is never stopped: a compositor from 2026.12.10 or older needs it until the next
  sign-in, also when 2026.12.11 was installed in between. It ends at the next restart. postinst's `daemon-reload` must stay: without it systemd
  tries the missing program every 3 s for good. Going back starts the older version's service again (postrm).
- **`libinput-tools`** stays in Depends and on the ISO only so that `kite-update --previous` works offline; drop it in a later release.
- **Checked** with real packages and systemd as PID 1: 2.1.79 to 2.1.81 to this in one session, and back to both. Its idle cost was
  0 wake-ups in 20 s and 16 MB, measured without a touchpad. **Not tried:** a real touchpad, `kite-update` itself.
- A hand-written `core plugins` list without `vswipe` loses the sideways swipe; nothing in KiteOS writes such a list.

## The pen on every title bar, Alt+Tab's card and the previews (2026-12-23, for KiteOS 2026.12.13: kite-wayfire-plugins 0.5.42, kite-wayfire 0.9.0-5+kite2)

- Wayfire gives a pen's tip to apps only. `kite-pen.hpp` takes it for kite-decor, kite-switcher and kite-peek, each only on its own
  node, after Wayfire has handled the event; moves and resizes go through Wayfire's own plug-ins (compositor/kite-wayfire/README.md, "The
  pen on title bars, Alt+Tab's card and the previews").
- **Windows that draw their own title bar** (GTK: most KiteOS apps) ask Wayfire to be moved or resized, and it takes only the serial of a
  mouse press or a touch. kite-decor answers for the pen: only while its tip is down on that very window, only with a serial that client
  was given for that tip, once per tip. X11 apps are not covered.
- **Reviewed** by a second agent that had not written it, on kite-wayfire with ASan and UBSan. Five faults, four of them older than this
  work and each able to end the session, all mended: a finger's resize with a pen or a puck near never ended; the same by a GTK
  window's own edge; Alt+Tab's grab stayed the pointer's focus after its screen was unplugged; a preview used a screen that had gone (no pen needed).
  Also: a button pressed before the lock screen or Task view came over it no longer acts.
- **Wayfire patches** (`patches/wayfire`): 04 a resize is over when it ends; 05 a maximised window pulled down quickly is restored; 06 an
  ended grab does not stay the pointer's focus; 07 a move is asked for once, not for ever, when the window does not reach the screen.
- **Battery:** no timer, nothing without a pen, a few comparisons per pen event.
- **Checked** with a simulated pen, finger and mouse: Files, Settings, GTK 3 and 4, two screens plugged and unplugged, over 120,000 random
  steps under AddressSanitizer. **Not tried:** a real pen, Brave, VS Code.
- **Open:** Wayfire takes serial 0 before any click in an app and after a finger lifts, so an app can start a move or resize of its own
  window unasked (it no longer ends the session); `join_views` (off in KiteOS).
- **Mended after the review** (2026-12-24): a finger taps on Alt+Tab's card and the previews as the mouse does; an app hears the lift it is owed when
  something comes over it under a pressed pen (Wayfire patch 09); a window pulled off maximised hangs under the pointer where it was held
  (kite-place, `keep_hanging`); a finger's first pull or tap on a kite-decor bar counts after the mouse was used, and a swipe in from the edge no longer
  closes a maximised window. Not tried with a real finger or pen.

## Ready for a developer's daily work: the infrared light, Testcontainers (2026-12-23, for KiteOS 2026.12.13: kite-shell 2.1.82, kite-machines 1.0.3)

Gaps in a developer's daily work, looked for with the Lenovo Yoga Slim 7 14IMH9 (83CV) in mind. **KiteOS has never started on that
model yet.**

- **Face sign-in on the 83CV would have failed: the infrared light.** Its Chicony camera (04f2:b7f5) only flashes the light a few
  times when it starts, so Howdy sees a dark picture. One setting of the camera's own (extension unit 14, selector 6, value
  01 03 02 00 00 00 00 00 00, on interface 2) keeps it on: found and used on that model under Ubuntu 26.10 on 2026-11-15 with
  linux-enable-ir-emitter 7.0.0.
  - `/usr/lib/kite/kite-ir-light` (kite-shell, Python, no new dependency) sends it. Table: `/usr/share/kite/hardware/ir-lights`.
    It writes only to a camera in the table, on the interface named there, when the camera says the setting has the table's length.
    It never searches: that is the part linux-enable-ir-emitter's makers warn about, and KiteOS still does not run that tool.
  - The camera forgets it when it powers down, so it is sent before every try: a PAM line `[default=ignore]` just before Howdy's
    (kite-signin writes it only where `kite-ir-light --needed` says yes; "Use your password instead" jumps five lines there, four
    elsewhere) and in `kite-face add`.
  - Blocks written before this version get the line when the place is unticked and ticked again. No such laptop runs KiteOS yet, so
    the postinst was left alone.
  - Battery: one short program per try, only on such a laptop; nothing anywhere else.
- **Testcontainers did not find Podman.** It looks for `/var/run/docker.sock`, then `$XDG_RUNTIME_DIR/docker.sock` (read in its
  .NET sources, 3.10.0 and 4.16.0), never the docker command's context, as MACHINES.md had said. kite-machines now has a drop-in for
  `podman.socket` with `Symlinks=%t/docker.sock`; the postinst makes the link for people who are signed in during an upgrade. A Docker
  of the person's own keeps the name. No process, nothing while idle.
- **Two open questions answered.** Debian 13's polkit (126-2) still has the set-user-ID helper and no sandboxed
  `polkit-agent-helper@.service`, so a password prompt can reach the camera (to do 11). The woofers' option is in Debian's kernel:
  `snd-sof-intel-hda-generic` of 6.12.122 has `hda_model`, and the codec's driver knows `alc287-yoga9-bass-spk-pin`.
- **Checked** in a Debian 13 container with systemd: `kite-ir-light`'s request number and structure against the kernel's headers, its
  answers with a stand-in camera; the password prompt's whole block in real Linux-PAM (a match, no match, the light failing, the
  method skipped); the link from the socket unit, on an upgrade and beside a file of the person's own; Testcontainers' clean-up
  container (ryuk 0.6.0) working through it on rootless Podman.
- **Only the laptop can tell:** whether the light comes on under Debian's 6.12 kernel and whether Howdy then knows a face; everything
  else about KiteOS on that model. **Not tried:** a real .NET test project.
- **Known limits for work use, not changed:** a call can share a whole screen or a browser tab, never one window
  (xdg-desktop-portal-wlr 0.7.1); with Secure Boot on the lid only sleeps; encrypted installs use LUKS1, which management tools that
  store a disk's key may not take (they tend to want LUKS2); no anti-malware. SSTP VPNs work with Debian's
  `network-manager-sstp` and `network-manager-sstp-gnome` (the plug-in loads, `nmcli` makes the connection, and its password dialog
  has the mode the shell's prompt uses; no real server tried).

## The coloured icons: Petal (2026-12-23, for KiteOS 2026.12.13: kite-shell 2.1.82)

Owner: "we need to redefine app icon (color icon), the symbol already ok. I want professional looks like windows you can use Tela icon
packs as reference"; then "make it looks good with overall kiteos design", and, after choosing, "I dont want the icon the same
rectangular shape. make it more variatif like current". Three directions were drawn for 18 icons (A Petal, B Flat near Tela, C one tile
for every app) and shown beside Depth on the desktop; the owner chose **A Petal**. It replaces Depth. The one-colour symbols are byte for byte as they were.
- **The look:** the real object in two or three soft planes, lit from the top left to the bottom right corner in colours that turn on the
  way (sky, indigo, violet, as in the default wallpaper and the kite); a soft shadow only on what a part covers, or what lies behind shows
  through; round corners (5 to 7 of 48 units) and round line ends, as Fluent's symbols and the shell's pills. No rims, no outline round paper.
- **How it was done** (`artwork/icons/kite-icons.py`): the finish is in one place, so it reached all drawings at once: TONES, the painter in
  `coloured_svg()`, `shade()`, `softer()` (R() and P() round the corners of older drawings), SHARP off. Then drawn anew: KiteOS's apps, the folder,
  picture(), pencil(), brush(), camera(), calendar(), clock_face(), and what is listed below. New building blocks: `card()` (a corner as given),
  `cog()`, `notes()`, `through()`, `lg()` with any number of colours.
- **Outlines of their own:** the 16 groups of apps and settings (scalable/categories) are objects now (scissors, flask, toolbox, mouse, ...),
  the thing their symbol shows, no signs on one square. So are fingerprint, face, gaming, flight mode, calls, sliders, character map. About 45 apps
  of other makers that stood on the same square have the object itself, or a bubble, hexagon, shield or disc. Apps whose own icon is a
  square (JetBrains', Notion, ...) keep one.
- **The 53 white line drawings are gone** (what "Symbols" above left open). An icon that shares its subject with a symbol takes the same
  Fluent icon in its **filled** form (`sign()`, `thing48()`; the names are SIGNS in symbols.py): thin lines faded at 24 px. 27 filled icons were
  added to `fluent/icons.json` by the import, from the same package (1.1.348, checksum checked). Fluent has nothing that truly matches
  Linear's columns, HubSpot's funnel and Evernote's note: those three stay KiteOS's own drawings; the mouse and the game console too.
- **Names:** the same 1,429 drawings and 1,718 second names; 3,700 files of the theme change (LICENSE is one); scalable/apps still lists 1,671.
- **Rights:** Tela is GPL-3.0: a reference for the style only, no file of it (or of Windows' icons) was opened, copied or traced. Canva made
  three concept pictures, to look at; none is in the repository. Its terms could not be read by a program; a search extract of them says
  that whoever makes a picture owns it, unless it holds content of Canva's library. Whether such files may be passed on alone was not confirmed.
  Other makers' apps: this change took no logo as a source. The long-standing ones that keep the shape people look for (WhatsApp, Gmail,
  Drive, Chrome, Discord, ...) keep KiteOS's own drawing of it from before, in the new finish; the marks are their owners'.
- **Footprint:** the theme takes 16.7 MB on disk when installed, as before (small files of which each fills 4 KB).
- **Battery:** nothing runs. Icons are drawn once per size and kept, as before. They are quicker to draw than Depth's (see Checked); not measured on the N4020.
- **Audited as if somebody else had drawn it** (owner: "audit and fix until it confident for release"). Every one of the 868 drawings was
  looked at at 16, 24, 32, 42, 48 and 96 px, and at Start's size as a 125 % screen shows it, on white or on dark; and measured, on all of them: parts
  outside the box, outlines that do not show on white, #202020, black or #383838, sizes, and every pair of apps compared at 24 px. Found and put right:
  - **Curved lines were lumpy** at 96 px (Blanket, Emacs, the coffee's steam, the kite's own tail): a line was a chain of pieces and
    fitting moved each by itself. `_outline()` now makes one piece of it, with round ends and joins.
  - Look-alikes: Google Docs and LibreOffice Writer were one picture, Google Earth was our globe; Lutris and Flycast, Help and About,
    RustDesk and TeamViewer, RPCS3 and Zoom, Google Cloud and Cloud, Travel and Traveloka were too close.
  - The big A of Font Viewer and FontForge was cut by 2 px; steam, wind and the logo's tail by less than one.
  - Too faint: Monday, Airtable and Sudoku on white (`PANEL`); the near-black grounds (X, Uber, Wire, Netflix, ...) on dark grey.
- **Tests:** new: signs are filled Fluent icons and all listed, groups have outlines of their own.
- **Checked**, on wip/2026.12.13: all of tests/shell but the icon tests in five parts (3,564 passed, 159 skipped, none failed) and the 35 icon
  tests (one of them needs a display: in the rig). kite-shell built before and after with build-packages.sh: the same 9,054 names, no
  broken link, every symbol folder identical, nothing outside the icon theme differs, 26 KB more to download (4.18 MB). The links of
  kite-qt-style's name theme (654 names) come out identical. Drawing the 518 app icons at Start's size takes 0.26 ms each, was 0.39 (on a PC).
  Pictures from the rig with the packaged theme: Start, taskbar, Files with 20 file types, Settings, the launcher editor and its icon
  picker, light at 100 %, dark at 125 %, and high contrast. The login and lock screens show no coloured icon of
  the theme; the installer has one, `kiteos-install` on its welcome page (looked at as a drawing, not in the installer).
- **Not proven:** a real screen, the N4020, a KDE or Qt app on screen, the ISO, `kite-update`.
  At the update an open session shows the new icons after signing out and in.
- **Versions:** not bumped. Only **kite-shell** changes; Notes, Machines, Phone and kite-qt-style carry symbols only.
- **Wallpapers and login screens** are the next step (owner, the same day): three directions are drawn, none is chosen or in the repository.

## Wallpapers and login screens: Silk (2026-12-23, for KiteOS 2026.12.13: kite-shell 2.1.82)

Owner: "also redefine all wallpaper and login screen using canva", "do research for wallpaper in the internet", "include the wallpapers and login screens
in this release too". Of three directions (Flower, Silk, Horizon) first "1 Flower", then, later and last, "**use Silk for the wallpapers and login screens**".
All 28 wallpapers and 11 login backgrounds are drawn anew in the look of the icons; with Bloom dark, Flower and Flower dark there are 42 pictures.
- **Bloom is the default and is silk:** three ribbons opening, light and dark (the picture shown as direction 2). Its file name is as it was, so everybody who
  never chose a wallpaper gets it, and new accounts too. The finished flower of the first choice is in the list as **Flower** and Flower dark.
- **One source, `artwork/backdrops.py`**, replaces the 39 SVG files (they are in the history). `render-wallpapers.py` renders it as before to
  1920 x 1200 JPEGs, now without scaling. Each picture is drawn 240 units further out on every side, as a blur fades at the edge of what is drawn.
- **Silk** is `ribbon()`: 170 strips between two curves, closer together at the edges, lit along their folds; where the curves cross, the sheet turns over.
  Bloom, Ripple, Lagoon, Waves, Nightfall, the sand of Dunes and the water of Coast are made of it, and the login pictures (`login_silk()`).
- **Names and subjects are kept** (a cabin is still a cabin), so what somebody chose stays chosen, and shows the new picture.
- **What was read** (principles only, no picture was opened, copied or traced): Microsoft on its December 2026 collection and on Bloom, KDE's
  wallpaper guidelines, GNOME's guidelines on backgrounds, Fedora's background basics. Taken from them: one form for the set; NAME and
  NAME-dark are one picture at two times of day (a test compares their shapes); the top left calm for icons; the strongest colour low, where
  the frosted taskbar and Start pick it up; one or two main colours; matte; light not white, dark not black; good when blurred.
- **Canva:** six concept pictures in all (three for the icons, three here), to look at; its credits then ran out. None is in the repository.
- **Text on the login pages** (main session: "also the small red-orange line under the password field and the clock at the top"): measured with
  `kitelock.wallpaper.acrylic()` at 1366 x 768 and 1920 x 1080 (what a 125 % screen shows), the worst tenth of what is behind. The salmon line
  (#ffb4ab) has 4.8 : 1 or more on all eleven (2.5 on the old default), the clock 4.6, the names and buttons in the corners 4.6. For that the
  pictures have a deep, calm middle. The lock screen: next section.
- **The lock screen's clock**, in the ink the shell picks, and white text on every frosted wallpaper: 3 : 1 or more (large text).
- **Banding:** 45 % of the rows sampled lie on flat steps wider than 40 px, 67 % in the old pictures; a step is one level of 255. **Shapes:** 1366 x 768, 16:10, 5:4, 21:9 and upright
  through the shell's `cover()`: the subject stays, upright screens cut it on the right.
- **Speed, memory, size:** the pictures have the size they had, so the first frame costs what it did: 40 to 110 ms to show, about 0.3 s to frost, on a PC.
  A 4K screen enlarges them twice, as before. 4.2 MB in all (was 3.1), every file under 200 KB; kite-shell is 5.49 MB to download (was 4.18 MB).
- **Accent:** worked out at each sign-in, the login screen's in postinst: Bloom #2971EA (was #2760F2), the login default #313FA4.
- **Where else they show:** first-start setup and the installer take the login screen's picture through `loginconf.background()`, Mica and the cover between
  login page and desktop take the wallpaper; none names a file that is gone. A picture that is missing falls back to Bloom, never to black (tried in the rig).
  Frosted copies are kept by the file's time and size, so they are made anew.
- **Checked:** every picture as rendered; in the rig the default desktop with Start (light at 100 %, dark at 125 %), the login screen at 125 %, first-start setup;
  all of tests/shell (3,600 passed, 160 skipped, none failed; with the icon tests) and tests/test-system.sh (468, none failed). The animation between page and desktop was not touched (branch wip/login-glitch).
- **Not proven:** a real screen (look for steps in the soft gradients on the Chromebook's panel), the N4020, the installer on screen, the ISO.

## A second screen: Super+P, and never a computer without a picture (2026-12-23, for KiteOS 2026.12.13: kite-shell 2.1.82)

The owner asked for "extend display to secondary monitor ... like windows options". The four ways were in Settings > Display already;
missing were Win+P's card and care for the moment the second screen goes.

- **Fault, reproduced in the rig with two simulated screens:** "Only the second screen", then its cable pulled: the laptop's own screen
  stayed off (Wayfire goes on with its invisible NOOP-1), and stayed so after signing in again without that screen. The same with a
  laptop that showed the other's picture: Settings took the screens as wlr-randr lists them, **the newest first**, so Duplicate could
  make the laptop's screen the copy. It is always the other one now (`randr.in_order`).
- **`kiteshell/lid.py` has the rules, in one place without GTK (`Look.decide`)**, on computers without a lid too. They go by which
  screens SHOULD have a picture (`mode`), never by which are lit: the idle timer and a cast darken screens without a setting.
  - No screen left with a picture of its own: the built-in one (else the first) comes on, with the mode it had.
  - The choice that led there is noted while it is in force (`only-screen.json`, with the screens it was made with: maker, model,
    serial), so it outlives the session; it is back when one of them returns and lights up, on any connector. Another screen extends.
    Choosing how the screens are used ends the note; a scale or a resolution does not.
  - Nothing lit though nobody is idle (`org.kiteos.Power1` State), twice in a row: the monitor in use does not light up (a bad cable,
    a dock without the bandwidth), and the screen that is off by choice comes on.
  - Lid closed in Duplicate: the copy gets its own picture before the built-in screen goes off, and copies again when it opens.
    Without that both went dark and lit about five times a second (found by the audit, seen in the rig).
  - Two screens left at one place are placed anew; the "only" choices leave no fixed place behind.
  - A command that fails is tried again from the same notes (three times, up to 5 s); more than 8 changes in 10 s: a pause instead
    of flicker.
  - A monitor that drops off the cable while everything is dark for idling: the laptop's screen comes on and is darkened again
    (`org.kiteos.Power1` State, `kite-power-key/screen-off`).
- **`kitesettings/arrange.py`** is the one way to change how two screens are used, for Settings and Super+P: first the screens that get
  their own picture, then the copies, then those that go off, so one is on at every moment, going back too. Duplicate, then "Only the
  second screen", used to leave both dark. "Go back" also restores `display-off.json` and the side (`kite-shell screen_side`).
- **Super+P** (`kiteshell/project.py`, action `project`; also KEY_SWITCHVIDEOMODE): PC screen only, Duplicate, Extend, Second screen
  only, as tiles like the power menu's. Super+P again goes round. "Second screen only" asks "Keep these display settings?" on that
  screen (15 s, as Settings; Enter alone goes back): a monitor that is plugged in but switched off shows nothing. With the lid closed
  "PC screen only" is not on offer, and the card shows the choice that counts when the lid opens. With one screen it says so and
  offers Cast. While casting without a cable it is written to open the Cast page instead.
- **`kite-shell-config` takes a lock** (`~/.config/kite/.shell-config.lock`, at most 5 s): two at once lost settings (16 of 120 in the
  test) or left the compositor an older file. Every caller gains.
- **From the same audit, for face sign-in:** an upgrade gives places ticked earlier the infrared light's line (postinst), and
  kite-ir-light's time limit no longer depends on how its parent treats SIGALRM.
- **Battery:** nothing runs for it. A screen or lid change costs one wlr-randr (as before on laptops; new on computers without a lid)
  and, with a second screen or a note, one kite-shell-config.
- **Checked** in the rig, before and after: unplugging while in use, locked, with the shell stopped as in sleep, with the lid closed and
  opened, signing in without the screen, Duplicate with the lid; the login screen's compositor does not read these settings. Every choice
  with real key presses, the display key, Escape, no answer, the cable pulled during the question, Super+P on the lock screen (nothing).
  `tests/shell/test_two_screens.py` runs the real code against a model of Wayfire's output-layout.cpp (`screens_model.py`): each
  finding of the two audits, every choice from every other one and back, with the lid, the cable or a look in the middle of it, and
  random plugging, choosing, lid, sign-ins and failing commands (240 runs; 9,600 more were run once).
- **Only a real computer can tell:** how long the dark moment is, a dock, which monitors drop off when they sleep, what logind does
  with the lid closed meanwhile, the keyboard's own key. **Not tried:** the Cast page from Super+P, a pen or finger on the card.
- **When testing in the rig:** Duplicate redraws all the time and the rig draws on the processor: use a tiny monitor (320 x 180), or
  the compositor answers too late. `wayfire/create-headless-output` crashes Wayfire when settings for the new name say `mirror`
  (it asks for the id of an output that a copy does not have): the simulator's own fault, a real monitor does not go that way.
- **Known and left:** a cast with the lid closed keeps the built-in screen in the desktop, where closing the lid does not sleep.
- **Still missing beside Windows:** the taskbar on every screen, dragging screens freely into place, more than two screens,
  Super+Shift+arrow to send a window across.

## Phone windows as sharp as the phone's encoder allows (2026-12-24, for KiteOS 2026.12.13: kite-phone 1.3.24)

Owner: "when the request screen is bigger from the max resolution, please lower the quality (scale), until it inside the maximum resolution ...
when resize scale again as bigger as possible ... the cap is our manual setting". The same rule as KiteOS Phone for Windows 1.1.10.
- **Size:** a window asks for its picture quality's share of pixels, or the largest picture of its shape the phone's encoder takes at that frame
  rate (`kitephone/encoder.py`, read once per phone from `dumpsys media.player`, kept as `encoder_limits` in phones.json), again at every resize. It was
  1920 pixels at most; that is still so when a phone does not say, and in Battery saver (`for_power`: 30 frames a second would allow larger ones).
  Up to 1.9 times the pixels at 60 frames a second, 2.25 at 30; the bit rates are as they were.
- **"Capture/encoding error"** above 1280 x 720 opens the window again at three quarters of that load, four times at most, kept until the agent
  ends. It used to switch the phone to H.264 for good.
- **A companion that does not answer** (a short Wi-Fi drop) is asked once more after 2 s and later again; it counted as not installed.
- **Slices:** H.265 frames in one to three slices up to 2880 x 1720 went through the own window's pipeline with a software decoder: the first frame shows,
  and all after it. (The Windows edition lost the first one.)
- **Not proven:** a real phone, the graphics chip's decoder at these sizes, what it costs on battery. A window opened again is not maximised again;
  scrcpy's own window is limited at opening only. To try: a maximised window at 100 % on a cable; the agent says "smaller now" when it steps down.

## Task view: the desktops are the user's again (2026-12-23, for KiteOS 2026.12.13: kite-wayfire-plugins 0.5.42, kite-shell 2.1.82)

Owner: "for task viewer I want the workspace thumnail behave like before, it always show, dont automatically remove empty, can add new
workspace even the previous is empty. can give workspace name". This takes back the dynamic desktops of 2026.12.11 (one empty at the end, always); the
cards, the movement, the search and the look stay.

- **The row of thumbnails is always there**, with one desktop too, with every desktop's name under it and "New desktop" at its end.
- **A desktop comes and goes only by hand:** "New desktop" (a click, a tap, a window dropped on it or between two), Ctrl+Super+D, "Move to" > New
  desktop; the X on a thumbnail, Ctrl+Super+F4. Its windows go to the desktop before it, the first one's to the next; the last desktop has
  no X. Nine at most (eight before 2026.12.11).
- **Names:** a click on the name under the picture (new), F2 (new), a right click, a finger or the pen held on the picture.
- **A click on a thumbnail goes there and closes Task view**, as before 2026.12.11; a click on a card at the side still stays.
- **The taskbar's flyout** has "New desktop" and an X on every desktop again.
- **Kept over a sign-out:** `desktop.json` has one entry per desktop again, empty ones too. At the update nothing is lost: 2026.12.11 and
  2026.12.12 wrote that list only when a name changed, so a list from before is mostly still there and its desktops come back; names were always kept.
  A session under way when the update lands keeps the old rule until signing out, and the shell writes nothing down in it.
- **New with it: the pen sees the X.** Task view did not take a pen near the screen for a pointer, so neither the windows' nor the thumbnails' X
  ever showed for it. Labels are drawn pixel for pixel now (one in a few was soft at 125 %).
- **How it works:** compositor/kite-wayfire/README.md, "kite-overview". New IPC call `kite-overview/add`; `desktops` takes the whole
  list, one name or a close.
- **Battery:** less than before: a window that opens, closes or moves no longer makes the plug-in look at the desktops. The one
  new timer is one-shot, after a finger's tap in the row, while Task view is open.
- **Checked** in the rig (Wayfire 0.9 without a real screen): mouse, keys, a finger's taps and holds, a simulated pen; signing out and in, the shell
  started again in the session, another program changing `desktop.json`, a stray `vwidth`; 100, 125, 150, 175 and 200 %, upright screens, light
  and dark, Reduce motion, the tablet layout; a second screen plugged in, used and unplugged while Task view was open. At rest, open or shut, with the pointer on
  the row or not: no processor time in 4 s. Random input under AddressSanitizer and UBSan, 14 runs of 40 to 50 s, some 6,200 actions with desktops
  added, removed and renamed, windows opened, closed and moved and screens plugged and unplugged: no report, and the row, Wayfire's grid and the
  names agreed after each.
- **Audited** by an agent that had not seen how it was made, with 8,519 random actions of its own under AddressSanitizer (touchpad swipes and
  finger movements too, sent by a throwaway plug-in), 10,189 malformed calls, screens pulled and the session locked at 8 to 10 different
  moments each, every kind of window, the shell killed and stopped, and lists as 2026.12.10 and 2026.12.12 write them. No crash and no lost
  window. Seven faults, all mended; then its scripts again, and 14 random runs more (15,545 actions) on the finished code beside the pen's
  and the second screen's changes, without a report:
  - a desktop removed while another one's name was being typed: the wrong one got the name (the order of two lines, in 2026.12.11 already);
  - "Reset the desktop" in Settings left the desktops as they were (new with this change);
  - one failed read of `desktop.json` in a session took every desktop but the first away; and writing it then would have lost its other keys;
  - two quick clicks on an X: the second went to a desktop and shut Task view, or added one;
  - a desktop closed while Task view was on its way out, or just before locking, could stay until the next slide;
  - a list that got shorter and longer again within a slide ended short;
  - names given in the session of the update, before signing out, were not kept.
- **Together with the second screen's work,** on kite-wayfire 0.9.0-5+kite2 in the whole desktop session: desktops added, removed and
  renamed under each of Super+P's four choices, chosen with Task view open too, and the cable pulled while the second screen was the only
  one, once in the middle of a slide with a desktop closed: all desktops, names and windows there on the built-in screen each time.
- **Found by that and mended: Super+P also opened Wayfire's own overview** (`scale`, whose default key it is) behind the card, every other
  time; while it was up Task view did not open. `[scale] toggle = none`. The other plug-ins' default keys were compared with
  KiteOS's: no other clash.
- **The audit's scripts and 12 more random runs (12,116 actions)** on that patched Wayfire, the last four with patch 07: no report.
- **Known and left:** Wayfire drops what it has to tell a shell that is frozen for hundreds of changes (some 130 unread events fit), so
  `desktop.json` is then behind until the next change of a desktop.
- **Not tried:** any real computer; a lid closed and opened; the on-screen keyboard under the name field; `kite-update` itself from a release (its steps were: new shell
  with the old plug-ins, then both new, with a list as 2026.12.12 writes it).

## Where the second screen is: left, right, above, below (2026-12-24, for KiteOS 2026.12.13: kite-shell, kite-wayfire-plugins)

The owner: "I want to be able to decide where the second screen is (top, bottom, left or right)".

- **Settings > Display** has a picture of the two (`kitesettings/screenplace.py`): screen 1 with four places round it, in the screens'
  real proportions; mouse, finger, Tab and Space; "Keep these display settings?" as for every change. Super+P's Extend uses the side that
  screen was on last; the card links to Display settings instead of offering four sides itself.
- **Placing** (`randr.places`): the two touch and never overlap. Beside each other they line up at the top, one above the other in the
  middle. Sizes are counted as wlroots counts them (single precision, fraction dropped): rounded, as before, a 1366 px screen at 125 %
  left a gap of one pixel that the pointer could not cross.
- **Which side** is kept per screen (`screen-places.json`: maker, model, serial, else the connector), and for one not seen before
  the side chosen last. `lid.py`'s `place_rule` puts them right after plugging in, a turn, another scale or resolution
  (`notify::geometry`), sign-in. A place written by hand stays while the two touch on the chosen side, also after another setting
  and after "Go back". Where nobody chose a side, only a gap or an overlap is mended, on the side the screen is on.
- **Which two:** the picture arranges two. The second is the one whose side was chosen, else the one beside the first
  (`randr.in_order`): a third screen plugged in does not take its place. Without a built-in screen the first is the one without a
  side. A side says nothing while the built-in screen is off (lid closed): the others stay where they are.
- **Mended with it** (two searches of the shell and the plug-ins for what takes screens to be side by side):
  - kite-place: a tall window let go low on the upper screen leapt to its top (its centre was under the edge).
  - A hidden taskbar with a screen below: 8 px of the edge feel the pointer instead of 2, after 120 ms, so that passing down to the
    other screen does not call it; a press on that edge reaches none of the bar's unseen buttons.
  - Window screenshots and recordings on the second screen caught the wrong place (window places count from their own screen).
  - Tab never got into a card of settings (`kiteui.Card.do_focus`): GtkListBox stops at a row that cannot take the focus.
  - The frosted title bar showed the old screen's wallpaper while dragged to the other one; the on-screen keyboard could come up on
    the other screen, in the wrong size; a cast's screen could lie out of the pointer's reach.
- **Battery:** nothing runs for it. A turn or another scale costs one look (one wlr-randr, one kite-shell-config).
- **Checked:** the rig with a simulated monitor: the four sides, 125 % beside 100 %, a turn, replugging, "Go back" and no answer, by
  pointer and by keyboard; the hidden bar passed, rested on and pressed; a window let go low, old plug-in and new. The model counts
  heights now: every rule above, and 6,000 random sequences (plugging, choosing, sizes, lid, sign-ins, failing commands) without an
  overlap or a gap. A fresh reviewer found nine faults (three screens, computers without a built-in one, places made by hand): mended.
- **Only a real computer can tell:** real monitors' names and serial numbers, a dock, a finger on the picture.
- **Known and left:**
  - X11 apps are told that the screens are side by side (`patches/wayfire/01-xwayland-scaling.patch`, `x11_output_box`): windows and
    menus are right, but something dragged from one X11 window to another across the upper and lower screen loses its way.
  - Snapping: the screens' shared edge still snaps (maximise at the lower screen's top, as left and right halves do already).
  - Two monitors of one make and model that tell no serial number share one side.

## Touch and pen with a second screen (2026-12-24, for KiteOS 2026.12.13: kite-wayfire-plugins, kite-shell)

- **Fault (old):** with the desktop extended, the touch screen of the laptop was spread over both screens: wlroots does that with a
  device mapped to no output, and KiteOS mapped it only while auto-rotate was on. In the rig, with a monitor above, none of four
  corner buttons could be tapped and a title bar did not move.
- **kite-touch alone maps now** (`kite-touch-map.hpp`, tests/touch-map.cpp), at every change of the screens and devices:
  the computer's own touch screen and pen to the built-in screen; while that is a copy, to the screen it copies; while it is off,
  to nothing (the whole desktop). `[input-device:NAME] output` still counts first. `tablet.py` no longer writes that setting (it
  takes away what an older version wrote), so kite-shell now depends on kite-wayfire-plugins >= 0.5.42.
- **Which are the computer's own:** those not on USB or Bluetooth, and all while no monitor is connected. On USB a port the kernel
  calls `fixed` (with nothing `removable` above it: a monitor's own hub), then the nearest size, which a touch screen shares with its
  panel (10 %). A touch monitor that fits none goes to the only monitor. Drawing tablets keep the whole desktop, as in Windows, also
  those that claim a screen: a pen needs a size that fits.
- **Where a finger is:** `kite::touch::point()` (wlr_cursor_absolute_to_layout_coords, as Wayfire's own touch code) for kite-decor,
  kite-hang, kite-touch, kite-edge and kite-touchpad; three of them had worked it out themselves. The long press measures on the
  finger's screen, not the pointer's, and a millimetre is right on a screen turned by a quarter (kite-edge too).
- **A screen that goes** is let go of at once: wlroots reads a mapped output's transform without noticing that it was freed.
- **Checked** in the rig with a simulated touch screen (stipc), 125 % beside 100 %, on all four sides: buttons in the four corners, a
  title bar, long press, swipes from the left, right and bottom edge, Task view; then with the laptop's screen turned, off, a copy or
  the original, and the monitor pulled. A fresh reviewer found ten faults, most in which device is whose: mended.
- **Only a real computer can tell:** what its devices say about port and size; a pen; a touch monitor.

## The windows of a screen that goes (2026-12-24, for KiteOS 2026.12.13: kite-wayfire-plugins 0.5.42, kite-shell)

- **Fault, in every version since 2.0, found by the Task view session in Wayfire's source:** pull a real monitor's cable, and its
  windows were on no screen until it was back; the same for "PC screen only", "Second screen only" and a closed lid (all of the
  laptop's own). preserve-output does that, and leaves simulated screens alone, so no rig had shown it.
- **`kite-screens`** (compositor/kite-wayfire/README.md) moves them to a screen that is left and back again.
- **Simulated screens that count as real:** preload into the compositor a library with its own `wlr_output_is_headless`, which looks at
  the caller (`dladdr(__builtin_return_address(0))`) and says no to preserve-output, but for NOOP-1; and a `wlr_headless_add_output`
  that sets `make` and `model` by size, so that a screen can come back under another name.
- **Checked** in a small Wayfire session with that: before (all windows on no screen), without either plug-in (all desktops' windows
  on one), with ours. The laptop's screen off and on, moved by hand meanwhile, another desktop, minimised, dialogs, focus, two
  monitors swapped, off and on at once, no screen at all. Random runs under AddressSanitizer (windows opened, closed, dragged,
  maximised, full screen; screens plugged, pulled, switched off, also in the middle of a drag): they found two faults, mended. A
  fresh reviewer found eleven more, mended. In the whole desktop: Super+P, the laptop's screen off and on five times with the
  taskbar moving along (no window creeps), a monitor that comes back while the session is locked (every key reaches the lock).
- **An update takes effect at the next sign-in**: a running session keeps preserve-output (see the README).
- **From the same day, once "known and left":** the lid closed while the screens were dark for idling counts when they are lit again
  (`lid.py` listens to kite-powerd's State); "Only the second screen" chosen in Settings under the closed lid stays; a cast's screen
  is put beside the others again; kite-ir-light no longer waits longer than 2 s for a camera that does not answer (a process of its
  own asks, and is left behind).
- **Only a real computer can tell:** real monitors' identities, what they do on the cable while asleep, a dock.

## Small text over pictures: the lock screen, the login page, the desktop's names (2026-12-23, for KiteOS 2026.12.13: kite-shell)

Owner: "if you still find another bug, please fix it". Found while the wallpapers were redrawn: the red line under the password field ("That password is
not right") had 1.3 to 2.6 : 1 on most wallpapers, dark ones too; the date and the hint under the large clock could vanish on a busy picture; the
music card had 2.5, the battery's tag 2.0. The frosted picture was darkened by its AVERAGE, so its light places stayed light.
- **Now every small text on the lock screen has 4.5 : 1 or more** without counting its shadow, in all but the worst fiftieth of what can be behind it: all 42
  pictures of ours and a white, a busy and a photo-like one, at 1366 x 768 and 1920 x 1080 (worst: date and hint 4.75, red line 5.0, music 5.0, battery 5.6).
- **The frosted picture** (`kitelock/wallpaper.py`): `finish()` no longer mixes a light picture with grey; it gives light places more colour. `calm()` then holds
  back light places (LIGHTEST in the middle, where the sign-in is; LIGHTEST_SIDES beside it) by multiplying, so that the colours stay; dark places are left
  alone. The login page, first-start setup and the picture in Settings > Users use the same one, so their silk is a little deeper too.
- **The large clock's page** shows the wallpaper itself. Only where the date would not read, `shade_clock()` darkens it (or lightens it, under dark ink) evenly from the
  top edge to under the text and fades out below. 28 of our 42 pictures are shown exactly as they are, Bloom among them.
- **Also:** the music card's glass 46 -> 72 %; the word "Password" darker; the hint no longer see-through; white words on a pale accent button in dark mode are
  dark (@theme_selected_fg_color); the chosen person's and setup's pressed button lighter by 14 %, not 20 and 28. The desktop's names: their dark plate is as
  strong as it takes (`desktopdata.plate()`), 54 % on white (was 34 % there and nothing on middle tones). The desktop's name when switching is a solid pill: fine.
- **Speed:** the cache keeps the frosted picture as small as it was worked out (28 KB, was 0.6 to 1.1 MB) and enlarges it when read, so a lock screen's first
  frame needs less work than before: 17 to 36 ms, was 34 to 47 (processor time on a PC, four pictures, two sizes). Making it takes what it took. Nothing runs while locked.
- **After the update** the old frosted copies are not used (VERSION 3); the shell makes the new one in the background after the next sign-in, and a lock screen
  before that makes its own while a dark tint stands in.
- **For the login page's saved pictures** (kitelock/cover.py, kite-greeter): their stamp does not know the recipe. With a picture of one's own on the login page
  they would keep the old shade: `cover.stamp(...)` in `write_covers()` needs `wallpaper.picture_key(background)` beside `background`.
- **Tests:** `test_lock_logic.py` measures ten pictures and the ink; `test_shell_fixround.py` the plate. In the rig: the real lock screen with a wrong password (100 %, and
  125 % in 1920 x 1080), the login page and setup in dark mode, the desktop. Not proven: a real screen, the N4020's times.

## Login without flashes (2026-12-24, for KiteOS 2026.12.13: kite-shell 2.1.82, kite-wayfire-plugins 0.5.42, kite-cage 0.2.0-2+kite2, kite-wayfire 0.9.0-5+kite2)

Owner, from a real computer: "check and fix login screen animation, it glich few times after booting and few times on login process".
- **Before,** filmed from outside a virtual machine: 1.7 to 6.1 s without a picture after the boot splash (8.3 s on a first start), black or one colour at 8 of
  9 sign-ins and all 9 sign-outs, a login page that jumped. **Now:** none in the author's films nor the reviewer's; Enter to the desktop in 3.4 s, was 4.9.
- `kite-boot-handover` (in place of `plymouth quit`) puts the boot splash's look (`boot-WxH.cover`, 4 bytes a pixel) on greetd's terminal, brings that to the
  front and ends the splash, all before greetd and the text logins start. **Nothing may start while plymouthd still has its terminal:** a first version
  let it, and a hung-up tty1 left greetd waiting for ever (review; forced timing, 3 of 6 starts). A splash that does not answer is ended by force.
- **The net,** once, in the background: a login screen that does not come, or does not stay 10 s, gets its terminal again, then one restart of greetd, then
  tty1's text login; never while somebody is at another terminal or the computer switches off.
- kite-splash sets `/sys/class/graphics/fb0/state` to 1 so that the console cannot clear the picture, until a compositor has the screen, another terminal comes to
  the front, 10 s pass, or it dies or stands still (a second process sees to that). Any member of the group video can set it, too
  (74-kite-splash.rules); that group can write the framebuffer itself already.
- kite-cage fades the login page in and out (SIGUSR1, `KITE_COVER_LEAVE`); the page appears once everything on it has answered (1.2 s; 4 s if its background
  must be made). Fades slower than 45 ms a frame are cut short. Damaged pictures are made again.
- **Checked:** 25 plain starts and 18 with plymouthd held by the reviewer, slow processors, every program killed in the middle, updates and going back in every
  mix, 800x600 to 4K, an encrypted installation with hibernation (GitHub). `journalctl -t kite-login` has each hand-over with its time.
- **Battery:** nothing runs outside these seconds.
- **Not tried:** a real computer (a panel that goes dark at a mode set, i915), NVIDIA, a turned panel, two different screens. A kernel panic during a hand-over is not
  seen on the screen, as before. If it still flashes: the time of it and `journalctl -b -t kite-login -o short-precise`.

## Task view with two screens: a window in the hand, a cable pulled (2026-12-24, for KiteOS 2026.12.13: kite-wayfire-plugins, kite-shell)

Owner: "fix the Task view drag between screens in this release too", then "fix Task view closing when unplugging a screen too". How both
work: compositor/kite-wayfire/README.md, "kite-overview".

- **A window that is being dragged when Task view opens stays in the hand**, held by the mouse, a finger or the pen, and every screen joins.
  Before, Wayfire's move plug-in kept the screen the pointer was on to itself. It can be dropped on any screen's card, a thumbnail or New
  desktop. At an edge the snap preview goes and the window is not snapped. A window being resized stays as large as it is.
- **Task view stays open when a screen is unplugged.** The windows that come over appear among the others; when the search field was
  there, another screen has it now, with the text and the chosen window; a window in the hand stays in it; a name being typed is kept. A screen
  that is plugged in joins. Task view shuts only when there is no screen left.
- **No old overview in the background any more:** when Task view cannot open (the session is locked), the shell no longer asks for Wayfire's own.
- **Task view opens right after a change of desktop too:** it did not for 0.3 s, while the desktops slid; the slide is at its end at once now.
- **Two fingers on the glass, a palm while the mouse drags, a right click in the middle of a drag:** the window stays with what holds it.
- **preserve-output** and the rig's screens: see "The windows of a screen that goes"; the preload library is `tests/rig/real-screens.c`.
- **Checked** in small sessions of the patched Wayfire (patches 01-07 and 09; the main cases and
  the whole desktop again with 01-11) with kite-screens, by mouse, finger and pen. Dragged into Task
  view and between cards: 84 of 84 in each of five arrangements (beside, above, below; 100 to 200 %; other sizes; Reduce motion), and in six more before the review's fixes. Pulled off
  maximised just before: 69 of 69, twice. Let go early, Escape, closed or locked in the hand, resize, three fingers: 91 of 91, three times.
  Screens pulled and plugged in every state: 62 of 62; with a window in the hand 86 of 86, twice; the last screen 51 of 51.
- **A fresh reviewer** found no crash, but eight faults, all mended, each with a test (145 of 145): a refused opening dropped the window; it
  was lost when its screen came back, or when the windows came over late; let go in the very moment of the unplug it stuck to the
  pointer; a screen whose desktops still slid did not join; any button's release dropped it; a palm took it from the mouse. Its other cases
  after that: 394 of 394, with the shell's real Task view among them (93).
- **Random runs** of everything together, screens plugged and pulled in the middle: 13 under AddressSanitizer after the fixes (some 60 before),
  no report. Two screens on different desktops were seen once, before `settle_soon()`; never again in more than 60 runs since.
- **Tests:** meson 23 of 23, tests/shell 3,839 passed; 3 more need symbolic links, which the Windows checkout they were copied from lacks.
- **In the whole desktop** with the real shell and keys, two screens: a window dragged by its title bar, Super+Tab or Super+W, dropped on the other screen;
  the search field's screen pulled after "fi": Task view on the other one, "l" typed there, Enter opens Files; plugged in again it joins (16 of 16). Super+P (20 of 20) and the cable (14 of 14), as for the desktops, too.
  That showed what the small sessions could not: **the two keys did nothing while a window was moved**, as Wayfire's command plug-in
  leaves plain bindings alone then. They are `always_binding_` now (wayfire.ini); Settings > Keyboard knows that kind (`xkb.BINDINGS`). On the lock
  screen and during Alt+Tab they do nothing, as before.
- **Known and left:** "only this screen" to "only that screen" in one go shuts Task view, as for a moment there is none. The pen put down while
  the mouse moves a window: the window then hangs on the pointer until the next click. That is Wayfire's move, without Task view too, and as in 2026.12.12.
- **In a session from before the update** (preserve-output until the next sign-in) a window in the hand of a pulled monitor is gone with it, as its others are.
- **Only a real computer can tell:** a real cable, a dock, a touch screen and a pen beside a second screen.

## Everything at once: five older faults and one new one (2026-12-24, for KiteOS 2026.12.13: kite-wayfire 0.9.0-5+kite2, kite-shell 2.1.82)

A fresh auditor ran all of the night's compositor work together, under AddressSanitizer, with mouse, finger, pen, keys, screens and the lock at random.
- **Super+Shift+Down with Start open ended the session** (Wayfire's grid looked at the wrong pointer; every time): patch 10.
- **A screen unplugged while locked** could end the session (11), and ended kite-lock, as gtk-session-lock takes a window's surface away before its
  lock surface: `remove_monitor` keeps the window now. Safe only together with 11; for a session
  that still runs the Wayfire from before the update, the kept window draws no more (`freeze_updates()`; see "The update inside a running session").
- **Locked means locked** (12): when the lock screen's program had died, or a screen came while locked, the desktop was seen until a lock screen had drawn,
  and **the app behind heard keys, clicks and touches**. A black curtain lies at the back of every screen's LOCK layer from the lock to the unlock; the plug-in
  owns it, no lock client does. Checked on every frame: none with the desktop in it, before in up to 27.
- **A screen plugged in as the settings are read again** ended the session (13): the pointer's theme was freed while the cursor still had it.
- **New with the finger on Alt+Tab's cards:** a tap on a card left a finger down for Wayfire for ever, and windows did not move any more, by the mouse either (14).
- **A program cut off with the pen on it ended the session some seconds later** (15; older: Debian's wlroots 0.18.2). Its tool object goes first, wlroots forgets the
  client but leaves its listener in the list of the surface, which is freed; the next app under the pen made it write there. Seen as a jump to a heap address
  and as "free(): invalid size" in the pointer's theme, both far from the cause. Shown with a lock program that was ended under the pen; closing foot, GTK 3, GTK 4 and
  X11 apps under the pen did not bring it about. **AddressSanitizer in Wayfire alone does not see such writes: build wlroots and libwayland with it, too.**
- **kite-lock killed again and again** waits 0.5, 1, 1.5, 3, 5, then 10 s before it starts again (lock.log); the screen is black meanwhile, and the password works after it.
- **Known and left:** when the only screen goes while locked, kite-lock still ends with a protocol error; black for about 2.5 s after the screen is back,
  then the lock screen. On a computer that needs more than 120 ms for a frame the first lock is black for a moment.
- **Not tried:** a real monitor, a real touch screen.

## The update inside a running session (2026-12-24, 2026.12.12 to 2026.12.13)

Tried in a container with the released packages of 2026.12.12, its real session on two screens that count as real ones, and `kite-update`'s own apt call.
- **Nothing ends:** Wayfire, taskbar and shell go on with what they have loaded; preserve-output stays until the sign-out (`until_sign_out()`). Moving,
  snapping, Alt+Tab, Task view, Start, Settings, a pulled screen: the same before and after, also after a changed setting and with the shell started again
  in the old session. Super+P's card comes at the next sign-in.
- **Found and mended: the lock.** The new kite-lock keeps the window of a monitor that was pulled, and its caret blinked on; the Wayfire still
  running has no patch 11 and used the freed screen. With the sign-in page on that monitor the first pull ended the session (2 of 2). The kept
  window does not draw any more: WAYLAND_DEBUG shows no request at all for its surface after the pull (before: a commit 4 ms later).
- **No worse than 2026.12.12 now, but no better before the sign-out:** a picture that is on its way as the cable is pulled still ends both, which only
  patch 11 mends. Same seeds, page at rest: both at the 9th pull with one seed, neither in 12 pulls with two others. Typing at that moment: both at the 2nd to 4th.
- **Many pulls in one lock:** about 16 MB more for each kept window (300 to 350 MB after 12), all given back at the unlock.
- **Sign out and in:** everything is new, the person's choices, desktops and shortcuts are kept. **Back to 2026.12.12** in a running session: it lives.

## Git Credential Manager (2026-12-24, for KiteOS 2026.12.14: new extra kite-git-credentials 1.0.0, kite-system 1.5.21, kite-storage 1.3.18, kite-shell 2.1.83)

Owner: "I need git credentials manager in kite os". An opt-in extra like Notes and Machines (App Centre, first start with its switch off,
`kite-update --add kite-git-credentials`), not on the ISO.
- **What it carries:** Git Credential Manager 3.0.2 from its maker's release, pinned with its SHA-256 in `scripts/git-credential-manager.conf` and
  put into the package tree by `scripts/fetch-git-credential-manager.sh` as `build-packages.sh` runs (`KITE_NO_DOWNLOADS=1`, or the older
  `KITE_NO_PHONE_TOOLS=1`, skips this and the phone tools). Debian has no package of it. 3.x is native code: no .NET, 55 ms a call. 14 MB, 45 MB installed.
- **Set-up is one line in /etc/gitconfig** (git has no folder for such pieces): the postinst includes `/usr/share/kite/git-credentials/gitconfig`,
  the prerm takes the line out, and the file too when nothing else is in it. Helper, keyring (`secretservice`), Azure's path. `~/.gitconfig` is read later
  and wins; `gh auth setup-git` goes on working for github.com, as it empties the list of helpers first.
- **Microsoft's broker is off, and its library (38 MB) left out.** It needs Intune, Edge and GNOME. With upstream's default (on), signing in to Azure Repos
  fails here with "Unable to load shared library 'msalruntime'", with the whole upstream release too; with it off the browser opens.
- **Its Depends are found by hand:** upstream names none of the libraries it opens at run time, and without libicu76 it aborts at once. ICU's
  package name changes with every Debian release.
- **Notes** never makes it open a window: kitenotes/sync.py already set `GCM_INTERACTIVE=never`; it uses a sign-in that is there.
- **Checked** in a clean Debian 13 container with the built package: kept in and read back from gnome-keyring, taken out again, no plain text on the disk;
  the windows for GitHub and Bitbucket; their button and Azure Repos open the browser at the right address; 63 ms to a plain "no" when prompts are off.
  `tests/test-git-credentials.sh` has the rest.
- **Not tried:** a whole sign-in with a real account, GitLab, and the windows on a KiteOS desktop (they are X11, so Xwayland's; at 125 % too).
  After a finger or face sign-in the keyring is locked, and its own window asks for the password first.
- **Known:** without a session bus (SSH) it says so and git asks in the terminal. It is not told apart from the person's other sign-ins on removal: they stay in the keyring.
- **Battery:** nothing runs until git asks.

## Login and lock screen: a glass card; the text boxes' focus (2026-12-24, for KiteOS 2026.12.15: kite-shell 2.1.84, kite-qt-style 1.0.3)

Owner: "make the login and lockscreen background lighter like in windows 11", "can we design new looks", "make sure the animation stay intact", "bottom outline in
input when focus looks weird, not like windows 11". Three looks were drawn on his wallpapers (Horizon, Glass card, Side); the card was built, as he left the choice open.
- **The picture keeps its own light** (`kitelock/wallpaper.py`, VERSION 4): 2026.12.13 had held its light places down so that small text read on it (`calm()`, gone),
  which made light wallpapers dark grey. Nothing is written on it any more but the large clock.
- **The card** (`ui.Card`, lock.css): 16 px corners, light glass with dark words on a light picture, dark glass with white ones on a dark one (`wallpaper.is_light()`,
  `.glass-light` / `.glass-dark` on the page). Each corner is one tray, not a chip for each button; the small clock and what is playing are glass, too.
  `test_lock_logic.py` measures ten kinds of picture: 7 : 1 for the words on the card, 4.5 for the trays and the error line.
- **It keeps its size** whatever it says: the finger's words stand over its hint now. Room for them only with a reader or a camera switched on (`Card.expect_signin`). On a low screen with the on-screen keyboard up the small clock goes.
- **Bottom left of the login page:** Accessibility in the bottom row, the people floating above it in a tray of their own (owner: "not in same container"). The menu is new there: larger text (the
  dots per inch, a quarter more) and high contrast (`.kl-contrast`: no glass, lines all round), kept in kite-greeter.json. Not on the lock screen: a lock surface cannot show menus.
- **Bottom right:** one Power button with Sleep, Restart and Shut down in its menu, where the login page had three; the lock screen keeps its Sleep button.
- **The movements are untouched:** FADE, the blur that fades in with the sign-in, the breathing finger, the boot picture into the page and the page into the desktop. For the
  last, `cover.compose()` draws the card's glass too (`Card.draw_glass`), and the spinner and its words take the ink that reads there (`cover.ink`).
- **The login page's saved pictures** now know the recipe (`wallpaper.picture_key` in `write_covers()`, cover.VERSION 2).
- **Text boxes:** with the focus the bottom edge itself is 2 px of the accent, cut by the round corners: a gradient under a transparent edge (`background-origin` and
  `-clip: border-box`); pills keep their whole outline. In kite-ui.css, its dark sheet, files, start, shell, lock, sysdialog, polkitagent, gtk-plain, gtk4-plain, and
  the Qt style (`drawFieldLine()`). `tests/shell/test_field_focus.py` keeps the strip out and looks at GTK's own pixels.
- **Every text box was looked at** (owner: "not just in login screen ya, but everywhere"), drawn with the focus in light and dark with the real theme. A box without a
  class in KiteOS's apps, number boxes, Clock's wheels, editable lists, joined boxes and the Wi-Fi password had the theme's thick grey frame: kite-ui.css styles
  `entry` and `spinbutton` themselves now, so a new box needs no class. A box of several lines showed nothing (GTK 3 has no :focus-within): `kiteui.lines_field()`.
  Also the desktop's rename box, Task view's desktop name, Start's folder name, and tall number boxes in other apps (a ring for each part before).
  Not fields, so left: Calculator's display, the text being typed on a page in Notes and Paint.
- **First-start setup and the installer** share the picture: their corner buttons' glass is darker (18 -> 52 %). The installer's comes with the ISO only.
- **The login page's saved pictures** now know the recipe (`wallpaper.picture_key` in `write_covers()`), the gap named in "Small text over pictures".
- **After the update** the lock screen's new picture is made in the background after the next sign-in, as for every new recipe. Nothing new runs.
- **Not tried:** a real screen; GTK 4 apps by eye.

## File-loss bugs, network folders, printers (2026-12-24, for KiteOS 2026.12.16: kite-shell 2.1.85, kite-system 1.5.22, kite-notes 1.1.3, kite-machines 1.0.4, kite-phone 1.3.25, installer)

Owner: an audit of the whole system, so that KiteOS "can replace windows that people using. and very stable"; then "start on the file-loss bugs", "fix all this" (compositor
socket, network shares and phones in Files, older printers, room made before the installer), "audit your works, after you confident enough, do release". An
independent review of the finished diff found 11 faults in it; all are mended and have tests.
- **Files, Undo** (`kitefiles/engine.py`, `undo.py`): `Result.pairs` is only what a job really made (of a merged folder, what went into it), `replaced` what it wrote over,
  `emptied` the folders a merge removed. Undo had put a merged folder whole into the Trash, with what was there before.
- **Names:** `rename_item()` for a change of case only. `same_entry()` goes by the folder's listing, not by inode numbers: a GVfs mount gives each spelling another one.
- **A drive's trash is somebody else's data:** a link in place of `.Trash-1000/files` made Empty Trash delete what it pointed at, and an absolute `Path=` could restore anywhere.
  `TrashDir.usable()` and `place_for()`.
- **Paint, Preview, Notes' export:** the ending added after the chooser's own question is asked about (`kiteui.confirm_replace`). Preview keeps a PDF's password through qpdf, which gets it on its
  standard input, never on the command line.
- **Backup:** `storage/volumes` and `docker/volumes` are in, images are not. rsync takes one unreadable folder for a disk fault and then deletes nothing anywhere, so on a drive with one copy
  (FAT, exFAT) deleted files would have stayed for ever: `closed_volumes()` finds them first, leaves them out by name and protects an earlier copy. A container's database is usually owned by a
  sub-uid and closed to the person: it is **named as left out**, not backed up (`podman unshare` could read it; not done). A network folder is remembered with its mount (`mount`) and never written to while unmounted.
- **Notes:** `Notebook.damaged` and `DamagedPage`: a page that cannot be read is shown as such, takes no input and is never written. A password change keeps the former keys sealed under the
  new one (`older`) and the files' former names (`files`); a page written offline under the old password opens. The merge sees "same `t`, other `enc`" as unchanged. `save_now()` answers whether it saved.
- **Machines:** the `reverting` marker goes once the revert was tried. `before_start()` finishes an interrupted one before the machine runs, never after.
- **Installer** (`probe.py`, `planner.py`, `model.py`): `gap`, the unused room beside a Windows partition, counts towards the share; Windows is shrunk only for the rest, or not at all.
  `CLOSED` names what a system may be in that cannot be seen (LUKS, LVM, RAID, ZFS, Btrfs, APFS ...); with one of these on the disk Erase is not chosen beforehand.
- **Compositor's socket:** `kite-session` puts it into `$XDG_RUNTIME_DIR` (`_WAYFIRE_SOCKET`); in /tmp it survived a crash and belonged to the last person. What starts programs unsets the variable.
- **Taskbar's speaker** (owner: "seems bigger than others"): Fluent's fills 16 of 20 px, Wi-Fi 11, the battery 10 to 13. `panel.status_size()` gives it the next smaller drawing (16 px, 12 high); the tablet
  layout's status bar draws all of them at 16 and has no smaller drawing, so it is as it was.
- **Network folders and phones:** kite-shell depends on gvfs-backends and gvfs-fuse. Debian 13 has no wsdd, so newer Windows computers are not listed by themselves: the address is typed.
- **Printers:** kite-system depends on 14 `printer-driver-*` packages, `foomatic-db-compressed-ppds | foomatic-db` and openprinting-ppds. The alternative matters: they conflict, and kite-update
  refuses an update that would remove a package.
- **Update on this laptop, simulated:** 2 upgraded, 42 new, none removed; 20 MB to download, 95 MB on the disk.
- **Battery:** no new timer or loop. The printer drivers are files. GVfs starts its monitors for phones and cameras when Files asks for them, and they wait for udev; what they cost in memory was
  not measured on a device. A backup reads the names in the volumes once more.
- **Not tried on real hardware:** an older printer, a Windows or NAS share, a phone on a cable, a real dual-boot disk with room made before, an encrypted Linux beside it.
- **Known gaps:** two computers that change a notebook's password at the same time; Notes 1.1.2 and older drops the former keys if it changes the password after 1.1.3 did; after a password is taken
  off, what another computer wrote offline under it stays sealed (kept, not shown).

## Files: a move to a card or stick waits for the drive itself (2026-12-25, for KiteOS 2026.12.17: kite-shell 2.1.86)

Found by the audit of KiteOS on the phone (kite-os-phone, `docs/desktop-lessons/apps.md`, section 8); its mended engine was taken over, with three changes.
- **The fault** (`kitefiles/engine.py`): a move to another drive flushed each copy's contents, gave it its name and deleted the source, but never wrote the name out. In a VM whose power
  was cut right after "Moved", 100 of 100 files moved to a FAT card were gone from both sides. With 2.1.86 all 100 are on the card, whole.
- **Now** the sources wait in `_moved` until `write_out()` (syncfs) has put copies, names and folders on the drive: after 64 files or 64 MB, at the end of a folder and of the job, and after Stop.
  When the drive cannot be written, all of them stay where they were.
- **A file that changed while it was moved** (a download, a recording; size or date) stays in its old place too, and Files says so.
- **Other than on the phone:** (1) `write_out()` also calls fsync on the folder: syncfs sends a FAT drive no order to empty its own cache and never reaches ntfs-3g, and the old fsync did both; folders of no
  local drive (device major 0: network, GVfs, FUSE, Btrfs) keep their fsync for each file. (2) Cancel, as the answer when the card or the source fails, no longer leaves Undo a record of files that never left.
  (3) With another drive mounted inside the folder, both are written out. Many selected files share one write, too; on the phone each had its own.
- **Cost in writes: fewer than before.** 500 files of 20 KB from memory to this laptop's SSD: 1,500 writes and 29 MB before, 234 to 362 and 12 to 17 MB now; 1.2 s before, 0.1 s now. 40 files of 4 MB: the same. FAT card in the
  VM, 100 files: 524 writes before, 39 now. syncfs also writes out what other programs have waiting for that drive. Copying is as it was. Nothing new runs.
- **Only a real card can tell:** whether it keeps what it says it has written when it is pulled out at once (cheap ones may not), how long the last write takes on a slow one, and exFAT and NTFS sticks (read in the
  source, not tried).

## The other fourteen faults of the phone's audit (2026-12-25, for KiteOS 2026.12.18: kite-shell 2.1.87, kite-notes 1.1.4)

Owner: "yes, fix all of them, then release", about the rest of the list in kite-os-phone, `docs/desktop-lessons/apps.md`, section 8. The phone's changes were taken over where they fit; what is
different here:
- **Archives** (`kitefiles/archive.py`): what stays free is 200 MB or a twentieth of what is free, whichever is less. The phone's plain 200 MB would have refused every archive on a small stick.
- **Names that are no UTF-8:** a Gtk.ListStore takes no such path, so the first one stopped the whole folder. `names.row_path()` / `path_of_row()` carry any bytes through COL_PATH; everything shown goes
  through `names.shown()` or `names.base()`. In Rename and Properties the field holds the name as shown, and left alone it renames nothing. `desktop.py` (`Item.label`) had the same fault.
- **"²":** `isdigit()` is true for it and `int()` refuses it. The same line stood in `kiteapps/imglist.py` (Preview's list) and `kiteshell/filesearch.py` (Start), mended too.
- **Recordings** (`screenrec.rescue()`, asked once as Screenshot opens): a piece that a program still has open is left alone (`in_use()`, /proc). Its age says nothing: wf-recorder writes only when the picture changes.
- **Passwords in addresses:** `read_bookmarks()` also cleans the file that 2026.12.16 and 2026.12.17 may have written.
- **Music:** songs without an album that had been given a common cover are left out of the saved library once, so only they are read again (`_borrowed_art()`). A long scan is shown and kept every 15 s.
- **Not taken over:** the phone's own JPEG cache of small pictures, its fsync at each write of a notebook page, "changed by another app" in Text Editor.
- **Tried** in headless windows of their own (cage, a private home and bus): Files, Properties, Rename, Trash and the clipboard with such names; Text Editor's two cases; Preview with a PNG of 60,000 x 60,000 (78 MB at
  its peak); Screenshot with a recording that was cut off; Music's scan; two photos in one second from Camera's test picture. Each new test fails on the code before.
- **Battery:** nothing new runs. Music saves its library every 15 s while a long scan lasts.
- **Not tried:** a real old card, a real camera, a recording cut off by a real crash, the desktop itself with such a name.

## An audit of the whole desktop (2026-12-25, for KiteOS 2026.12.19: kite-shell 2.1.88, kite-system 1.5.23, kite-storage 1.3.19, kite-notes 1.1.5, kite-machines 1.1.0, kite-phone 1.3.26, kite-firewall 1.0.2)

Owner: "do UI/UX audit, functional audit on all part of kite os desktop including the kite apps ... make sure everything functional, run fluidly. also do stress test on UI ... long text makes the
container grow bigger, please do wrap. some toggle appear as state button, use toggle where it fits"; "fix everything you found, commit in every step"; then "why task manager not shows the docker process?",
"make the process under machine process", "check closely the machine app functional and ui and all button. also the ui not close enough to docker desktop (i mean the option it offer) and feel empty",
"for testing use 1st choice in docker this laptop, then github", "do until everything done". What was found and mended, part by part, with what is left: **docs/audit/*.md**; the rules it was
judged by and how it went: **docs/AUDIT-2026-12-25.md**. Only what the next session needs is here.

- **The rig, `tests/desk`** (read the docstring of `desk`): the whole desktop of a checkout, on a computer that runs KiteOS, in six seconds, with the graphics chip, without installing anything or reaching the
  desktop in use: bwrap with the packages laid over /usr, buses, home, sound and D-Bus stand-ins of its own, no network. It clicks and types by the words on the screen, says what is cut, pale, nameless or
  too wide (`check`), what grows with a long text (`long`), late frames and hold-ups (`frames`), runs Python in any program (`eval`). `stress` uses the desktop at random and says what broke.
  Two or three desks at a time on 8 GB; `KITE_DESK_SLOTS`. A second monitor, real devices and PAM are not in it.
- **`tests/local/run.sh`** runs the tests as GitHub does, in Docker or Podman here, on what is in the checkout. First here, then GitHub (owner).
- **The new Start** (owner's pictures and words, all quoted in docs/audit/start.md; "include that in this release"): `start.py` keeps the drawer, `startpages.py` and `startkit.py` the cards, rows and folders, `startapps.py` the apps, `startresults.py`
  the search, `startcommands.py` the ">" lines and `>kill`, `startfoot.py` the foot, `startdata.py` all that needs no GTK. All Apps is by the alphabet now; the person's own order lives on in Pinned. An older
  shell can still read `start.json`. Audited by two agents who had not built it: docs/audit/start-audit.md.
- **Machines** (docs/audit/machines.md): Docker Desktop's options for a local engine, page by page. A reviewer proved 25 faults in it against a real Podman before it was released, six of which lost data; all are mended.
  With another engine than Podman 5.4 try volumes, `--rm` containers and images in use first.
- **Shared toolkit** (`kiteui.py`): `label(lines=)`, `wrap_words()` (no hyphens in names), `short_words()` for buttons and menus, `let_go()` for what a scroller holds (GTK 3 never freed it), `SideList`,
  `focus_place()`/`focus_at()`, `wheel_scrolls_page()` in every `Row`; `kitespoken.py` names a button by its tooltip for a screen reader, in the shell too. CSS `kite_accent_text`; muted words are 70 %.
  High contrast makes an app light (`Follower.high_contrast`), as dark mode's names on that theme were black on black.
- **Settings' pages:** `BasePage.later()` shows an error card with "Try again", `save()` puts a refused change back and says why, `widgets.sync_rows()` leaves rows alone that look the same.
- **Task Manager's Machines row:** by cgroup and conmon's or the shim's own words (only 64 hex digits are believed). `endable_pids()`: never a process of a machine that cannot be ended here. On this computer
  `docker` is Podman; the row was "conmon" nine times.
- **Every drag starts with `kitetouch.safe_drag(widget)`** before `drag_source_set()`/`enable_model_drag_source()` (or asks `pointer_nowhere(event)`): GTK 3 takes a drag's surface from the window under the pointer, and when
  a window comes or goes at that instant there is none, "Error 22 dispatching to Wayland display" ends the whole program. The shell went so when a desktop icon was dragged as Start opened. `test_safe_drag.py` names one without it.
- **How it was released:** all tests in Docker, then the whole build with its VM test on main by hand (`gh workflow run build-iso.yml --ref main`), and only then the tag: a tag offers the packages to installed computers some
  15 minutes later, long before its VM test is done. The last release was also installed in a Debian container and updated to the new packages there: no error, `dpkg --verify` clean, Start's folders kept, and back again.
  **Not tried:** real hardware, a finger on glass, two screens, a hanging network drive.
- **Apps in scopes** have `OOMPolicy=continue`; an account has 512 inotify instances (kite-system's sysctl): six test desktops used up Debian's 128, and an ordinary desktop has 70.
- **GitHub keeps** a run's ISO and packages for 2 days, the VM's pictures and the plug-ins for 14.
- **Independent review** of the finished difference: 15 faults in the audit's own work, all mended with tests. Do that again for anything of this size.
- **Changed on purpose, may be noticed:** see "Changed" in docs/release-notes/2026.12.19.md.
- **Battery:** nothing new runs. Less than before: no microphone level before Test, Music's and Task Manager's timers rest while unseen, closed windows no longer listen to the compositor, no program for each
  setting read, a question from Files does not hold the computer awake.
- **Known:** four tests fail on this laptop before the audit too and pass on GitHub (`test_report_name_and_folder`, `test_driver_window_data`, two of Cast), and one of test-system.sh needs real root.
- **Not tried on real hardware:** the lists at the end of each docs/audit file. First to look at on a real computer: the lock with a finger or face, a real access point (WPA3), a stick with a large copy, App Centre
  installing while it is closed, an external disk's new fstab line, the on-screen keyboard over Start and Quick settings.
- **Proposals nobody has answered yet** (owner's taste): the last lines of each docs/audit file.

## The phone's lessons, copies that go on, Start's folders over Start, a new start screen (2026-12-26, for KiteOS 2026.12.20)

kite-shell 2.1.89, kite-system 1.5.24, kite-storage 1.3.20, kite-wayfire 0.9.0-5+kite3, kite-wayfire-plugins 0.5.43, kite-qt-style 1.0.4, kite-notes 1.1.6, kite-machines 1.1.1, kite-phone 1.3.27, kite-firewall 1.0.3.

Owner: "2,3" (interrupted copies; the audit's small ideas), "kite os phone port have lesson learn for desktop kite os, implement all of them, do audit when you confident do release", "Fix all the finding along the way"; on Start:
all quoted in docs/audit/start.md; and through the phone's session: "also the botting screen I want it black with nice kite os icon, name and spinner", kite "A", "include in his release".
How it went and what was decided: **docs/LESSONS-2026-12-26.md**; each lesson with done / was there / left out and why: **docs/lessons/*.md** (shell, apps, compositor, tests, system; audit-safety and audit-use are the two
auditors who had built nothing of it). Only what the next session needs is here.

- **Files' journal** (`kitefiles/journal.py`): what a copy or move is about to do is written down before it does it; a run that did not end is offered again. 30 undo steps.
- **Start's folders** open in a panel over Start (`startapps.Pane`), as square as the number of apps allows (`startdata.folder_shape`).
- **Text Editor** closes without a question and keeps drafts (`kiteapps/drafts.py`) that know the file they came from: before writing it compares with the disk.
- **One window group for each `kiteui.Window`:** kite-apphost has most apps in one program, and a question in one of them made all the others deaf. A dialog must have its parent (`transient_for`).
- **Video and Camera** hand the picture to the compositor (`kiteapps/under.py`): off with `"picture": "gl"` in video.json / camera.json.
- **The password guard** (`kite-password-guard`, three pam-auth-update profiles) only ever delays; each error in it lets PAM go on. tests/test-password-guard.sh, 68 checks with real PAM.
- **Updates:** what is being installed lies in `/var/cache/kite-update/pending`; `kite-update-finish.service` ends it before the sign-in, from copies in /run (going back takes its own files away), and gives up after two failures
  (`pending/gave-up`). `rescue()` fetches KiteOS's own packages that are half there. tests/test-update.sh breaks a real dpkg on purpose; `tests/update/released.sh` goes from a released version to the checkout and back.
- **Nothing in a maintainer script may be able to fail for a reason of its own:** the start-up image with the new picture is made by `kite-start-picture.service` after the installation. As dpkg's trigger, one that could not be made blocked every update.
- **The start screen:** `artwork/render-start.py` from `start-kite.svg`. Plymouth's two-step places things only by a part of the screen's height, so the ring and the picture have the same part (.6) and the picture is empty there: the distance is
  the same on every screen. `kitelock/cover.py` reads the theme and draws the same.
- **Signed releases** are built and off until the owner makes a key: docs/SIGNED-RELEASES.md.
- **`wf.methods()`** waits up to 15 s, once: a compositor that was busy at the sign-in passed for one without plug-ins.
- **A dark screen:** patches 17, 21, 24 and `kite-power-key`: any key lights it and is not passed on.
- **A crash without an explanation:** a stress run (seed 301, 08:58) ended Wayfire with a segmentation fault, and its log was thrown away with the desk. After it: more than 60 runs of the same kind, 32 with all of Wayfire under the address
  sanitiser, 300 turned screens and 72 rounds of the hostile scene, none of which found anything. Keep each run's log before `desk down`. How the sanitiser's Wayfire was built: DEB_*FLAGS_APPEND with
  -fsanitize=address in build-patched.sh, -Db_sanitize=address -Db_lundef=false in build-compositor.sh, no strip; then `desk up NAME --over` with ASAN_OPTIONS=detect_leaks=0.
  Found later: that desk had never been taken down, and a deleted file held open still had the log of everything but Wayfire: it ended (status 255) at 08:58:20 as the Phone app was starting (org.kiteos.Phone1), 19 s after Brave. 80 starts of the Phone app
  beside Brave and 27 random runs with both (`stress` opens the Phone app now, and keeps its log when something broke) found nothing.
- **Battery:** the kernel options `rcu_nocbs=all workqueue.power_efficient=1` (`/etc/default/grub.d/kite-idle.cfg`), not measured; Video 63 % to 14 % of a core in the sandbox. New that runs: nothing without an occasion.
- **Not tried on real hardware:** the new boot line on the Chromebook, a finger on glass, two screens, replies to Telegram or Brave, real headphones, a modem, a laptop asleep at the login page, the start screen on a real panel.
- **Left out:** an encrypted home for installed computers (encryption.md), rows made while a list scrolls (audit-fluid.md 4, to be measured), the start-up image with this computer's drivers only is built and off (`kite-small-start on`).

## Everything on the next list, a black boot menu, and an audit (2026-12-26, for KiteOS 2026.12.21)

**Released, Latest** (tag on c92c32da; run 51961925484, VM test 110 of 110; before it the whole build with an encrypted install, run 51954042599). kite-shell 2.1.90, kite-system 1.5.25, kite-storage 1.3.21, kite-notes 1.1.7, kite-machines 1.1.2, kite-phone 1.3.28 (the last three need kite-shell 2.1.90). The compositor is that of 2026.12.20.

Owner: "Do all, audit and release", to the list of the function check and the black boot menu. The list with done / left out: **docs/NEXT-2026-12-26.md**; what was found when every function was used: **docs/lessons/functions.md**;
the auditors' reports: the ends of **docs/lessons/audit-safety.md** and **docs/lessons/audit-use.md**. Only what the next session needs is here.

- **Folder moves** (`kite-storage`): each is written down first in `moving.tsv` beside the state; `heal` finishes or undoes what was broken off: at the start of the computer (`kite-storage-heal.service`, only when there is something) and of every command that changes something.
  **It deletes no copy on trust:** only when each file in it is in the one that stays (`drop_copy`), else it becomes `NAME.kept-DATE`. `KITE_TEST_CUT=moment` ends it there; `tests/test-storage-cuts.sh` tries every moment times what a person may do before the repair. A lock keeps it to one at a time, and logind's block keeps the computer on for the last steps.
- **Backup** knows for each folder that lies elsewhere when it was last copied whole (`"whole"` in the state): only then "as it was before" is said.
- **A question that deletes** (`kiteui.confirm(destructive=True)`, desktop.py) takes no press for 0.7 s: a double click on the one before answered it.
- **Proxy:** GNOME's setting stays the only one; `ui/kiteproxy.py` makes the variables for programs of the session, `/usr/sbin/kite-proxy` (polkit `org.kiteos.proxy`) writes it down for root. Brave reads GNOME's setting because the session calls itself `KiteOS:GNOME`.
- **Printing:** `ui/kiteprint.py`. No window of its own while it prints: that took the keyboard. Copies and page ranges are not kept for the next document.
- **`x-kite.answer`:** the notification category for the answer to a button that was pressed (a refused Restart, a tile): it comes up in spite of Do not disturb.
- **Boot menu:** `/etc/grub.d/06_kite_black`, tried by kite-system's postinst (`black_menu_fits`), which leaves it out where grub-mkconfig would not take it.
- **Session log** is cut at each lock of the screen (`kiteshell/logsize.py`).
- **Battery:** nothing new runs by itself. Printers on the network are asked for only while Settings > Printers is open.
- **Not tried on real hardware:** a printer, a disk pulled out in the middle of a move, a proxy of a real office, the boot menu on the Chromebook and beside Windows, HEIC from a real iPhone.
- **Left out:** changing the system's language without a terminal; the sign-in page of hotel Wi-Fi; `~/.config` as an absolute link with an older backup; what "may wait" in the auditors' reports.

## Everything that was still open, two audits, and Recent (2026-12-27, for KiteOS 2026.12.22 and 2026.12.23)

**Released, Latest** (tag on 8039e45d; run 52046337021, its packages job repeated once as GitHub refused a download for some seconds; before it the whole build with an encrypted install, run 52037251595). kite-shell 2.1.92, kite-system 1.5.26, kite-storage 1.3.22, kite-wayfire 0.9.0-5+kite4, kite-wayfire-plugins 0.5.44, kite-machines 1.1.3, kite-notes 1.1.8, kite-phone 1.3.29, kite-firewall 1.0.4. **2026.12.22** was 2026.12.21 and the first half of Recent (kite-shell 2.1.91).

Owner: "Do still open one, audit and fix ALL the finding.... the release them. I WANT EVERYTHING FIXED"; "can we make it 2 release, one including the recent apps, one the full release"; "in release 23 please look start menu recent closely", "try open it from pinned apps".
The list with what was done: **docs/NEXT-2026-12-27.md**; how, per area: **docs/lessons/all-{compositor,language,storage,apps}.md**; the auditors' reports with their second looks: **docs/lessons/audit-22-{safety,use}.md**. Only what the next session needs is here.

- **Recent in Start** is the four apps opened last, pinned or not, wherever they were opened: `taskbar.count_use` (each new window), `appscope.note_use` (each launch by the shell, also of an app that runs already), `start.note_use`. Windows of the first 20 s are the sign-in's.
- **What is a person's is done as that person** (kite-storage, `own`): root touches nothing by name in a home or on what a home's folder leads to. A folder moved once was a way to root (S1). tests/test-storage-owner.sh.
- **The compositor's crashes:** patches 25 to 38. The best explanation of 26 December's: an X11 window that closed while it had been asked for another size left two pointers that were written later into somebody else's memory (28). A crash leaves `~/.local/state/kite/wayfire-crash-*.log`;
  `scripts/explain-crash.sh RECORD SYMBOLS` names the lines, the symbols are on the release (`kite-*-symbols_*.tar.xz`). `tests/film/ends.py` ends the released Wayfire in each way on purpose; `tests/film/crowd` finds new ones.
- **A question that closes** gives the keyboard to its own window (patch 25).
- **Languages:** `kite-language` (root, polkit org.kiteos.language) makes one; /etc/default/locale is a link to /etc/locale.conf again. Output of other tools is read in English (tests/shell/test_english_tools.py finds a call that forgets it). Dates in words: `ui/kitedate.py`; no region: the day first.
- **Sign-in pages of networks:** NetworkManager asks Debian's address at each connection and once an hour (21-kite-connectivity.conf, a switch in Settings > Network); `kiteshell/netsignin.py`, `kite-wifi-signin` (the browser that is there with a profile of its own). tests/signin/run.sh has a made-up hotel.
- **Files' icon views** are `kitefiles/grid.py`, a Gtk.IconView without a model that draws only what is on the screen.
- **A cast** asks for both places in the muxer before anything flows, and gives the sound's back when it stands still (`cast/media.py`).
- **Tests: nothing is passed over in silence any more.** The container has a display (xvfb), cage, GStreamer, g++, libvirt, all languages; the shell's tests run four files at a time, and once more as an ordinary account; `-rs` says what is still passed over. Ninety-eight had been, and one of them would have shown the cast without its picture. `tests/local/each.sh` runs three suites at a time.
- **Battery:** one small request an hour and at each connection for the sign-in page; the switches for what may wake the computer are set by the sleep hook. Nothing else is new that runs.
- **Not tried on real hardware:** a real hotel, two real screens (Super+P with Task view open; locked with the lid closed), a pen beside a mouse, a real external disk pulled out, a real sssd, a real TV, a finger that drags a file, Orca's voice.
- **Left out on purpose:** an encrypted home for installed computers; a key for signed releases (only the owner can make it); typing Japanese or Chinese (needs an input method); KiteOS's own words in other languages; the matters of taste at the end of docs/lessons/all-apps.md.

## Web Apps, forms, picture subtitles, and the way out (2026-12-27, for KiteOS 2026.12.24)

RELEASE_LINE

Owner: "filling in and signing PDF forms in Preview", "picture subtitles from DVDs and Blu-rays in Video", "check screen continuity from booting to login screen and from desktop to shutdown/restart", web apps on Brave's engine with a background worker; "Do until you confident then release them all". State while it was made: **docs/NEXT-2026-12-27b.md**. Each part was built by one helper and audited by another, two or three times: **docs/lessons/audit-24-{pdf,video,webapps}.md** say per finding what became of it.

- **Web Apps** (docs/WEBAPPS.md, docs/lessons/web-apps.md): `kite-webapps` is the window, `usr/lib/kite/webapps/kitewebapps` the engine, `kiteshell/webapps.py` the one waker (`Keeper`). A profile per app under ~/.local/share/kite/webapps; Brave without a window over a pipe (two descriptors, no port); messages are taken by `page.js` and sent on by KiteOS. Window and background take turns by a lock. `tests/webapps/run` tries it with the real Brave (not in run-all: the container has none).
- **Forms in Preview** (docs/PREVIEW.md, docs/lessons/pdf-forms.md): `pdfform.py` (fields, signatures), `formview.py` (controls on the page), `pdffile.py` (holding, checking, limits), `signing.py`, `signatures.py`. A PDF is held open from the start, and nothing takes the old one's place before it was read again. Fields are matched by page, place, name and kind, never by counting. About a signature only what openssl proves is said.
- **Subtitles in Video** (docs/lessons/picture-subs.md): they no longer pass through GStreamer's selector (it hung): `substream.py` takes them from the demuxer, `picsub.py` decodes, `picfile.py` reads files, `subwords.py` reads words and guesses encodings, `picview.py` draws.
- **The way out** (docs/lessons/screens.md): `kiteshell/farewell.py`, `kitelock/leaving.py`, kite-farewell.service, `kite-splash --until-off`. The film rig is `tests/vm/film`.
- **Not tried:** web apps with somebody signed in, their memory limit in effect, real sleep; a real disc's subtitles; Acrobat; the way out on real graphics; a shell that is stopped altogether still costs a shutdown 30 seconds.
