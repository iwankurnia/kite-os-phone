# KiteOS 1.x and KiteOS 2: resource footprint

Measured on 2026-12-02 in Docker containers on the owner's Windows laptop.
KiteOS 1.x is `main` at 97603b4 (v1.6.0: XFCE on X11, picom, kite-desktop
1.4.13). KiteOS 2 is `v2.x` at 2c04f92 (Wayfire 0.9 + kite-shell
2.0.0 + kite-wayfire-plugins 0.5.5). Raw numbers were kept as `footprint-v1-v2.csv` in the measuring session's
scratch folder (not in git); nothing here was measured on real hardware.

## Summary

Idle desktop, no apps open, measured 130 to 190 s after the session started
(median of three fresh sessions each):

| Measure | 1.x (XFCE, X11) | 2 (Wayfire, kite-shell) | Difference |
|---|---:|---:|---:|
| Session RAM, PSS | 334.8 MiB | 209.0 MiB | **−125.8 MiB (−38 %)** |
| Session RAM, PSS without the software-OpenGL libraries (LLVM, Mesa) | ≈ 277 MiB | ≈ 142 MiB | ≈ −135 MiB |
| Session RAM, sum of RSS (counts shared pages once per process) | 848.1 MiB | 264.4 MiB | −583.7 MiB |
| Processes in the session | 31 | 9 | −22 |
| Threads | 112 | 69 | −43 |
| CPU time used in 60 s | 0.01 s (0.02 % of a core) | 0.00 s (0–0.03 %) | both below the 10 ms tick |
| Context switches per second (wake-up proxy) | 1.5 | 1.1 | −0.4 |
| Session start to panel on screen | 1.69 s (1.35–2.24) | 1.12 s (0.95–1.39) | −0.57 s |

With the four everyday apps open (1.x: Thunar, xfce4-terminal, Mousepad, XFCE
Settings; 2: Files, Terminal, Text Editor, Settings), each on its default
view, no input, median of three 30 s samples:

| Measure | 1.x | 2 | Difference |
|---|---:|---:|---:|
| Session RAM, PSS | 405.7 MiB | 388.1 MiB | −17.6 MiB (−4 %) |
| What opening the four apps added (PSS) | +70.9 MiB | +179.1 MiB | +108.2 MiB |
| Sum of RSS | 1063.0 MiB | 630.3 MiB | −432.7 MiB |
| Processes | 37 | 14 | −23 |
| CPU in 30 s, no input | 0.07 s (0.23 %) | 0.00 s | |
| Context switches per second, no input | 23.8 | 2.4 | −21.4 |
| The 15 s after a 1-pixel pointer move | 316 switches/s, 0.23 s CPU | 0.1 switches/s, 0.00 s | |

App start, launch to the window being mapped (median of five rounds, run
one version at a time; min–max in brackets):

| App | 1.x | 2 | Difference |
|---|---:|---:|---:|
| Files | Thunar 165 ms (97–917) * | kite-files 395 ms (308–1094) | +230 ms |
| Terminal | xfce4-terminal 275 ms (268–3094) | kite-terminal 355 ms (198–609) | +80 ms |
| Text editor | Mousepad 241 ms (20–1103) | kite-text 349 ms (198–1070) | +108 ms |
| Settings | xfce4-settings-manager 169 ms (111–462) | kite-settings 580 ms (333–671) | +411 ms |
| All four | 850 ms | 1679 ms | +829 ms |

\* Thunar opens its window in the `Thunar --daemon` process that XFCE keeps
running all session (6 MiB PSS at idle); the KiteOS 2 apps start a new Python
process each time.

Disk (package Installed-Size, resolved with apt in `debian:trixie` with
`--no-install-recommends` like the build, Brave, ONLYOFFICE, VS Code and
kite-howdy left out of both because they are the same):

| Measure | 1.x | 2 | Difference |
|---|---:|---:|---:|
| Whole ISO package set: packages | 1040 | 1008 | −32 |
| Whole ISO package set: Installed-Size | 2577.8 MiB | 2498.0 MiB | −79.8 MiB (−3 %) |
| Desktop list only (`kite-desktop.list.chroot` and what it pulls in): packages | 603 | 587 | −16 |
| Desktop list only: Installed-Size | 1202.8 MiB | 1146.7 MiB | −56.1 MiB |
| ISO | 2,373,128,192 B = 2263.2 MiB (v1.6.0 release, part00 + part01) | 2,350,903,708 B = 2242.0 MiB (artifact `kiteos-iso`, run 46860338371, 665d99e) | −21.2 MiB (−0.9 %) |

The v2 ISO size is the artifact's size as GitHub reports it, which is a zip of
the ISO; the ISO is mostly an already-compressed squashfs, so the zip is close
to, but not exactly, the ISO's size. Run 46852117104 (6dcbcc8) gave
2,350,721,436 B. Neither was downloaded.

**In short:** KiteOS 2's idle desktop uses about 125 MiB (38 %) less RAM in
22 fewer processes and wakes a little less; with four apps open the gap
shrinks to about 18 MiB, because each KiteOS 2 app is a Python GTK process of
35–40 MiB PSS where the XFCE apps are 9–19 MiB C programs, and the apps take
about twice as long to show a window (0.35–0.58 s against 0.17–0.28 s). With
the apps open and nobody touching the computer, 1.x keeps waking about ten
times as often (Xvfb and picom repainting about nine times a second). The
installed system is about 80 MiB smaller and the ISO about 21 MiB smaller.

## Top processes

Idle, PSS in MiB (median of three sessions), context switches per second:

| 1.x process | PSS | RSS | ctx/s | | 2 process | PSS | RSS | ctx/s |
|---|---:|---:|---:|---|---|---:|---:|---:|
| Xvfb (X server) | 63.9 | 88.7 | 0.30 | | wayfire (compositor) | 120.6 | 130.8 | 1.10 |
| wrapper-2.0 (5 panel plug-ins) | 43.0 | 173.3 | 0.02 | | kite-shell (panel, Start, notifications, quick settings, polkit agent, …) | 80.4 | 97.8 | 0.03 |
| xfce4-session | 40.6 | 75.8 | 0.02 | | gvfs-udisks2-volume-monitor | 3.0 | 10.3 | 0 |
| blueman-applet | 28.7 | 56.1 | 0.02 | | gvfsd | 2.1 | 7.7 | 0 |
| kite-start | 26.6 | 58.7 | 0 | | dconf-service | 1.0 | 6.0 | 0 |
| kite-switcher | 23.4 | 50.7 | 0.02 | | dbus-daemon (session) | 0.8 | 4.1 | 0 |
| xfdesktop | 18.1 | 38.9 | 0.02 | | swayidle | 0.5 | 3.3 | 0 |
| kite-window-guard | 17.9 | 39.9 | 0.03 | | dbus-run-session | 0.3 | 2.2 | 0 |
| obexd (started by blueman) | 10.3 | 18.5 | 0 | | kite-shell-guard (sh) | 0.2 | 1.8 | 0 |
| xfce4-panel | 10.3 | 38.6 | 0.13 | | | | | |
| xfwm4 | 10.0 | 37.3 | 0.07 | | | | | |
| nm-applet | 9.1 | 27.4 | 0 | | | | | |
| xfsettingsd | 6.2 | 22.9 | 0.17 | | | | | |
| Thunar (daemon) | 6.1 | 22.1 | 0 | | | | | |
| xfce4-screensaver | 5.8 | 22.7 | 0.08 | | | | | |
| xfce4-notifyd | 4.2 | 18.7 | 0 | | | | | |
| xfce4-power-manager | 2.9 | 16.3 | 0 | | | | | |
| picom | 2.1 | 6.4 | 0.22 | | | | | |
| 8 more (gvfsd, xfconfd, dbus-daemon, dconf-service, xfconf-query, start-compositor, 2× kite-accent-watch, sleep) | 5.5 | | 0.42 | | | | | |

With the four apps open (PSS MiB): 1.x Xvfb 79.2, xfce4-session 40.7,
wrapper-2.0 ×5 39.9, kite-switcher 35.3, blueman-applet 28.2, kite-start 25.9,
**Mousepad 19.4**, kite-window-guard 18.2, xfdesktop 17.9, **xfce4-terminal
12.7**, **Thunar 11.5**, **xfce4-settings-manager 9.2**. KiteOS 2: wayfire
171.6, kite-shell 58.0, **kite-files 39.6**, **kite-settings 38.9**,
**kite-terminal 36.6**, **kite-text 35.4**. Wayfire grew by 51 MiB for four
windows (window buffers and textures under software OpenGL); kite-shell's PSS
fell by 22 MiB only because the apps now share its libraries and PSS splits
shared pages between the processes that map them.

Where the two display servers' memory goes (idle):

- wayfire 121 MiB: libLLVM 55.4, heap 28.3, Mesa libgallium 10.9, anonymous 7.8,
  wayfire + wlroots + plug-ins about 4.
- Xvfb 64 MiB: libLLVM 25.8 (Mesa's software GLX), anonymous 17.2, heap 14.4,
  shared memory 2.0. xfce4-session also maps Mesa: 26.0 MiB of LLVM and 4.5 of
  gallium of its 40.5 MiB.
- Software-OpenGL libraries across the whole session: 1.x 57.7 MiB (Xvfb 26.5,
  xfce4-session 31.2), 2 67.4 MiB (all in wayfire). Taking them out gives the
  ≈ 277 / ≈ 142 MiB row in the summary.

## Wake-ups and timers

Neither session has a repeating timerfd. Wayfire holds one one-shot timer
(next expiry about 110 s ahead at the sample; most likely the idle
timeout, which input re-arms). The rest, seen as context switches over 60 s idle:

- **1.x**: the most frequent waker in the container is `start-compositor`, a
  shell loop that checks the power mode with `sleep 5` (0.40 switches/s, a new
  `sleep` process every 5 s, 12 forks a minute). Then Xvfb 0.30/s, picom
  0.22/s, xfsettingsd 0.17/s, xfce4-panel 0.13/s (clock), xfce4-screensaver
  0.08/s, xfwm4 0.07/s.
- **2**: wayfire 1.10/s (46 threads, many of them llvmpipe workers; which
  thread wakes could not be told apart in the container), kite-shell 0.03/s
  (about two a minute, probably the clock), nothing else.
- **Apps open, no input**: 1.x 23.8/s, of which Xvfb 9.5 and picom 9.2 (a
  repaint about nine times a second; probably a blinking text cursor, not
  pinned down) and Thunar 3.4. KiteOS 2: 2.4/s, nearly all wayfire.
- **After one pointer move with the apps open**: 1.x does about 15 s of
  repainting at roughly 148 frames a second in Xvfb and picom (316 switches/s,
  0.23 s of CPU, about 4,700 switches per nudge), plus xfwm4 and XFCE Settings
  at 8/s. KiteOS 2 showed 0.1 switches/s. This is the clearest battery-relevant
  difference found, but it was seen on Xvfb with picom's xrender backend and
  needs checking on the device (`powertop`, `kite-resource-report`).

CPU time while idle was below the kernel's 10 ms accounting tick for both
(0.00–0.02 s per minute), so the containers cannot rank the two by idle CPU;
context switches are the better signal here.

## Method

- **Containers.** Both ran with `--cpus 2 --memory 4g --shm-size 1g --init`
  (an init that reaps exited processes; without it a zombie `picom` from an
  earlier run made `start-compositor` think picom was running) at 1366×768,
  `/run/kite/power` = `balanced`, `NO_AT_BRIDGE=1`, a system D-Bus, user
  `kite` (uid 1000).
  - **1.x**: `debian:trixie` with main's tree (`git archive origin/main`, LF
    line endings), its kite packages built with `scripts/build-packages.sh`
    and `scripts/build-patched.sh` (kite-docklike, kite-screensaver,
    kite-power-manager-plugins; same versions as the v1.6.0 release), then
    everything in main's `kite-desktop.list.chroot` plus `blueman` (1.x's base
    list; it starts an applet) and `xvfb`, `--no-install-recommends`. Session:
    a session bus at `$XDG_RUNTIME_DIR/bus` (as systemd's user bus would be),
    `Xvfb :1 -screen 0 1366x768x24`, then `/etc/X11/Xsession startxfce4` as
    LightDM runs it, so the Xsession.d hooks (kite-user-init, the picom start)
    ran as on the ISO. A first session before the measured ones did the
    first-login set-up (`kite-layout --first-login`).
  - **2**: the `kite2-rig` image, plus the rest of the branch's
    `kite-desktop.list.chroot` installed, `kite-wayfire-plugins` built with
    `scripts/build-compositor.sh` and installed, the package trees copied in
    with `rig-sync`, then `/usr/lib/kite/shell/kite-session` under
    `dbus-run-session` with the rig's headless environment (Wayfire headless
    output, Mesa llvmpipe through the rig's vgem node). wayvnc and noVNC were
    not started.
- **Measured.** For each version three fresh sessions (all processes of the
  user killed between them); each settled 130 s, then a 60 s window. The
  script is a variant of `tests/measure/measure-procs.py`: it takes the
  user's processes instead of a chroot's, reads PSS and RSS from
  `/proc/PID/smaps_rollup`, CPU from utime + stime, voluntary and involuntary
  context switches summed over all threads, and lists timerfds from
  `/proc/PID/fdinfo`. It ran as the session user (the containers have no
  `CAP_SYS_PTRACE`, so root could not read the user's smaps). The measuring
  tools themselves were left out of the counts; `gpg-agent` was left out of
  1.x (Xsession starts it only because there is no systemd user socket).
- **Panel time**: from just before the display server starts (Xvfb, or
  `dbus-run-session` that starts Wayfire) to the panel being mapped: 1.x
  `xdotool search --onlyvisible --class xfce4-panel`, 2 Wayfire IPC
  `window-rules/list-views` showing `kite-panel` mapped; polled every 25 ms.
- **App start**: launch to a mapped, visible window of the app (1.x `xdotool
  search --onlyvisible --class`, 2 `wlrctl toplevel find app_id:`), polled
  every 25 ms, from the home folder; window closed politely between launches;
  five rounds, a pointer nudge and 15 s quiet before each round. A first set
  of timings taken while both containers were busy at once is in the CSV
  (`*-launch-concurrent`) and gave the same picture with more noise.
- **Apps open**: launched one after another, 20 s to settle, then the samples.
  A pointer nudge before each sample, needed to keep the lock screen away in a
  longer run, set off the 1.x repaint burst, so the "no input" numbers come
  from samples taken 40 s after the last nudge; the burst was measured
  separately.
- **Disk**: in a clean `debian:trixie` container per version (with contrib,
  non-free and non-free-firmware), each branch's own kite .debs in a local
  repository, `apt-get install -s --no-install-recommends` of every package
  list, plus what the image already has; sizes from `Installed-Size`.
- **ISO**: `gh release view v1.6.0 --json assets` and
  `gh api repos/iwankurnia/kite-os/actions/runs/<id>/artifacts` (sizes only).

## What v2 drops and adds (whole ISO package set)

v2 drops 83 packages (124.9 MiB). The largest: `cpp-14-x86-64-linux-gnu` 33.7
(the C preprocessor, pulled in only because `x11-xserver-utils` needs it for
`xrdb`), `libmagic-mgc` 9.9, `xfce4-panel` 7.8, `xserver-xorg-core` 6.1,
`thunar-data` 5.6, `xfce4-settings` 5.5, `blueman` 4.1, `xfdesktop4-data` 3.9,
`xfce4-power-manager-data` 3.2, `xfwm4` 2.9, `kite-desktop` 2.3, `libisl23`
2.2, `libaspell15` 2.2, `xfce4-terminal` 2.2, `xfce4-session` 1.9, `mousepad`
1.9, `libxfce4ui-common` 1.8, `xarchiver` 1.7, `hunspell-en-us` 1.5,
`kite-screensaver` 1.4, `libexo-2-0` 1.4, `xfce4-notifyd` 1.3, `ristretto` 1.2,
`thunar` 1.2, `xfce4-appfinder` 1.0, and LightDM, picom, mate-polkit,
kite-docklike, kite-power-manager-plugins and smaller XFCE libraries.

v2 adds 51 packages (45.0 MiB). The largest: `wayfire` 9.8, `kite-shell` 7.5,
`fonts-wqy-microhei` 5.0, `dmz-cursor-theme` 3.5, `xwayland` 2.4,
`libqt6waylandcompositor6` 2.3, `kite-wayfire-plugins` 1.8, `openvpn` 1.7,
`network-manager-openvpn` 1.4, `greetd` 1.2, `libwlroots-0.18` 1.2,
`qt6-wayland` 1.0, `gnome-themes-extra-data` 1.0, then `libwf-config1`,
`qt5-gtk-platformtheme`, `network-manager-openvpn-gnome`,
`qt6-gtk-platformtheme`, `libnma-gtk4-0`, `pulseaudio-utils`,
`libgtk-session-lock0`, `libarchive-tools`, `wl-clipboard` and smaller ones.
OpenVPN, the CJK font and the Qt Wayland/theme packages are features, not
desktop overhead.

## Caveats

- **Containers, not a laptop.** No GPU, no real input devices, no battery,
  backlight, Wi-Fi or Bluetooth hardware; NetworkManager and BlueZ were not
  running, so nm-applet, blueman-applet and the KiteOS 2 quick settings had
  nothing to react to. udisksd, upowerd, polkitd and accounts-daemon were
  started over D-Bus in both containers alike and are not counted.
- **Software rendering, and not the same kind.** 1.x: Xvfb (a memory frame
  buffer; real 1.x runs Xorg with the modesetting driver and glamor on the
  GPU) and picom with its xrender backend, as shipped. 2: Wayfire on GLES2
  through Mesa's llvmpipe. Mesa's LLVM-based renderer accounts for 58 MiB of
  1.x's idle PSS and 67 MiB of 2's; on a real GPU those libraries are mapped
  but mostly untouched and GPU memory is not in PSS at all, so both would show
  less RAM, Wayfire probably more so. Repaint costs (the 1.x burst after a
  pointer move, Wayfire's 1.1 switches/s) are software-rendering numbers.
- **No systemd user session in either**: PipeWire, WirePlumber,
  gnome-keyring (started by PAM at login in both), xdg-desktop-portal and the
  gvfs units run on real hardware in both and are not counted. 1.x's polkit
  agent (mate-polkit) exits without a logind session, so 1.x is missing it
  (one more GTK process on the device); KiteOS 2's agent is part of kite-shell and is
  counted.
- **The v2 container also has kite-desktop's files** (the rig copies them in;
  the v2 ISO no longer carries the package). None of them started: the
  KiteOS 2 session skips 1.x's autostart entries.
- **Launch times are noisy** (single outliers of 1–3 s on both from the
  host's load; Mousepad's 20 ms is a leftover window being found). Medians of
  five are shown; treat differences under about 100 ms as noise.
- **The package sizes are Installed-Size** of the resolved set on top of the
  `debian:trixie` image; the ISO also has live-build's base, hooks, the
  Fluent theme and firmware files, which are the same in both.
- **One build each**: 1.x = v1.6.0 tree (main 97603b4); 2 = 2c04f92 for RAM and
  CPU, 665d99e for the ISO artifact.

## What only real hardware can show

- **Battery drain**: idle and light-use watts, and wake-ups per second from
  `powertop` on the Chromebook (N4020) and the Yoga, for both versions,
  especially whether 1.x's repaint burst after pointer movement and its
  `start-compositor` `sleep 5` loop show up, and what Wayfire costs per frame
  on the GPU.
- **GPU paths**: Xorg glamor + picom against Wayfire GLES2 on Intel UHD 600 and
  Arc graphics: frame times, GPU memory, the RAM the real Mesa drivers take
  (`sudo kite-resource-report` on 1.x; the same PSS method on 2), and whether
  Wayfire's idle wake-ups drop without llvmpipe's worker threads.
- **Boot to usable desktop**: kernel + systemd + LightDM against greetd, to
  panel shown, with `systemd-analyze` and a timestamp from the shell. The
  container number above is only the session part, from the display server
  starting to the panel being mapped.
- **App start on slow storage and CPU**: the eMMC and the N4020 will stretch
  Python's start-up (KiteOS 2's apps) more than a fast laptop does.
- **Memory pressure**: how each behaves with Brave open on the 4 GB
  Chromebook (zswap, earlyoom, the protected UI slice).

## After the shared app host

Measured on 2026-12-02 in a container of my own from `kite2-rig` (the same
set-up as above: the branch's desktop list installed, kite-wayfire-plugins
built, `--cpus 2 --memory 4g --init`, 1366×768, `balanced`), KiteOS 2 at
549d92e as it was (**before**) and with the shared app host (**after**,
`kite-apphost` and the `kite-app` clients; design in `docs/DESKTOP2.md`,
"The shared app host"). The host serves Files, Text Editor and Settings of
the four apps here; Terminal stays its own process. Each RAM run starts from
a fresh session (every process of the user ended first), settles 85 s,
then opens Files, Terminal, Text Editor and Settings one after another
(8 s each), waits 12 s and takes three samples 30 s apart (they were
identical). For the runs the host's idle time was set to 60 s
(`KITE_APPHOST_IDLE`, so "after it exits" could be measured; the default is
10 minutes) and the rig's headless variables (`NO_AT_BRIDGE`,
`LIBGL_ALWAYS_SOFTWARE`, `GDK_BACKEND`) were put in the D-Bus activation
environment, as kite-autostart does with the session's own on the device.

RAM, PSS in MiB:

| Measure | Before | After | Difference |
|---|---:|---:|---:|
| Session, no apps open | 199.8 | 200.2 | 0 |
| Session, the four apps open | 378.9 | 335.4 | **−43.5 (−11 %)** |
| What opening the four apps added | +179.1 | +135.2 | **−43.9 (−25 %)** |
| The same without Wayfire (window buffers vary by ±10–20 MiB between runs) | +129.0 | +79.0 | −50.0 |
| The apps' own processes | 149.6 (4 processes) | 95.7 (host 55.2 + Terminal 40.5) | −53.9 |
| Files + Text Editor + Settings | 113.0 (39.5 + 34.9 + 38.6) | 55.2 (one host) | **−57.8 (−51 %)** |
| Sum of RSS, session | 619.4 | 495.6 | −123.8 |
| Processes in the session | 13 | 11 | −2 |
| A second Files window (the app's process) | +4.5 | +6.2 (the host) | about the same: both were one process per app already |
| All windows closed, 10 s later | 261.0 | 304.9 (host idling: 54.6) | +43.9 until the host exits |
| After the host's idle exit | | 263.1 | as before (Wayfire keeps some of its buffers in both) |

Opened one by one, the host grows by what each app adds: Files first 49.1
(Files on its own: 48.0; the first app carries Python, GTK and the
toolkit), then Text Editor +3.4 and Settings +7.3, against 36.3 and 39.2
for them as their own processes. (Opening Terminal, a separate process,
made the host's PSS fall by 4.6: PSS splits the shared libraries between
the processes that map them.)

Launch to a mapped window, ms (median of five, min–max), measured as above
(`wlrctl toplevel find app_id:` every 25 ms from the spawn, the window
closed and 6 s quiet between). **Cold**: no host running (killed before the
launch), so it includes D-Bus starting the host and its GTK import.
**Warm**: the host running (the app's window was closed 6 s before). Two
runs after, one before; a second "before" run, taken while another
container was running the test suite, was 358 / 215 / 261 / 352 ms and is
left out as disturbed.

| App | Before | After, cold host | After, warm host |
|---|---:|---:|---:|
| Files | 276 (247–392) | 352 (310–436); 296 (294–332) | **61 (61–66); 82 (60–257)** |
| Text Editor | 209 (166–254) | 193 (187–250); 221 (214–250) | **31 (31–56); 35 (34–37)** |
| Settings | 301 (296–343) | 335 (294–440); 353 (335–643) | **65 (62–165); 152 (64–157)** |
| Terminal (not hosted) | 193 (167–245) | 163 (161–239); 222 (188–252) | 169; 192 (no host involved) |

The client itself (`sh` → `kite-app` (bash) → `gdbus call`, the app
already open so the host only raises it) took 5–7 ms; forwarding to an open
app the old way (a second Python process importing GTK, then GApplication's
own D-Bus call) took 150–165 ms. A cold host is about as quick as a
standalone app was (it does the same imports, plus the D-Bus start and
`gdbus`'s introspection round trip: Files and Settings 20–75 ms slower in
these runs, within the noise of Text Editor's); every later launch within
the idle time is 4–9 times quicker.

Battery: with Files and Text Editor open and no input the host made no
measurable wake-ups in 60 s (0 CPU ticks), and none in 30 s with no window
open (one GLib timeout is armed then, for the idle exit; no timerfd while
windows are open). It costs memory, not wake-ups, while it idles: about
55 MiB PSS for up to 10 minutes after the last window closes (2 minutes in
Battery saver), against nothing before. The device numbers to check: the
cold start on the Chromebook's eMMC (Python's start-up dominates there),
and whether 10 minutes is the right idle time on the 4 GB machine.
