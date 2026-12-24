# Audit, reviewer 1: install, end-to-end walk, regressions against 1.5.16

Reviewer 1 of the full audit (`docs/desktop2-briefs/Z-audit.md`, steps 1, 2
and 2b), 2026-12-01/02, branch `v2.x` at `ed7b089` (checkpoint
34). Reviewer 1 did not build any of it. Findings only: nothing was fixed.
Screenshots are in `tests/rig/out/au1-*.png` (not in git).

Severity: **blocker** / **should** / **nice**. Per the audit plan, every
"worse" or "missing" against 1.5.16 is a blocker unless the owner has already
accepted it; those whose impact is small are marked "(regression rule)" so
the owner can accept them in one go.

## How it was run

- **Build** (container `kite2-au1-build`, clean `debian:trixie`):
  `scripts/build-packages.sh` produced kite-chromebook 1.0.2, kite-desktop
  2.0.0 (transitional), kite-shell 2.0.0, kite-storage 1.1.4, kite-system
  1.4.0; `scripts/build-compositor.sh` produced kite-wayfire-plugins 0.4.0
  (meson tests: 0 failures). Both scripts ran without errors.
- **Install** (container `kite2-au1-setup`, clean `debian:trixie` with
  non-free-firmware): `apt-get install --no-install-recommends` of all six
  .debs together: exit 0, no errors. Then the ISO lists `kite-desktop`,
  most of `kite-base` (no kernel, boot loader or Plymouth), `git vlc
  system-config-printer simple-scan`, plus test tools (wtype, wlrctl, grim,
  python3-dbusmock, gcc and headers for `rig-keys`). Brave, ONLYOFFICE, VS
  Code, fprintd, fwupd and kite-howdy were not installed (vendor repositories
  or hardware). The Fluent theme was copied from the `kite2-rig` image (the
  ISO hook downloads it). The icon-cache loop of hook 0500 was run.
- **Boot**: the image booted with **systemd as PID 1** (`kite2-au1`;
  private cgroup namespace with cgroups remounted writable, `/dev/dri` only,
  no privileged mode). Rig-only adjustments: wlroots headless variables in
  `/etc/environment`; a oneshot pointing `renderD128` at `card0` (as
  `tests/rig/in/entry` does); NetworkManager, BlueZ and UPower masked so the
  `rig-laptop` stand-ins own their names; `/etc/kite/greetd.toml` with
  `vt = "none"` (no VTs in a container), applied the way hook 0500 does it
  (drop-in removed, `kite-session-switch wayland`). Failed units at boot:
  only `keyd` (no uinput) and `kite-hibernate-firstboot` (no root UUID),
  both container artefacts.
- **Login**: greetd started our greeter in cage; a **new account** `kite`
  (uid 1000, made after install, Calamares' default groups, fresh home from
  `/etc/skel`) logged in through the greeter with its password.
  `gkr-pam: unlocked login keyring` at the first login.
- **Driving**: `rig-keys` for real key codes, `wtype` for text (it drops the
  first character now and then: the two failed greeter logins and one Wi-Fi
  password were that, not the product), `wlrctl` for the pointer.
- **Upgrade path 1.5.16 → 2.0**: container `kite2-au1-up`, see step 2's last
  rows.

## Step 1: build and install

| # | Step | Result | Screenshot |
|---|---|---|---|
| 1.1 | `build-packages.sh` in clean trixie | pass (5 debs) | |
| 1.2 | `build-compositor.sh` in clean trixie | pass (kite-wayfire-plugins 0.4.0, tests pass) | |
| 1.3 | All .debs installed together | pass, exit 0 | |
| 1.4 | kite-shell postinst makes greetd the login screen | pass (drop-in, `default-display-manager`, `display-manager.service` → greetd); prints a wrong hint, A1-30 | |
| 1.5 | Boot with systemd, greetd + greeter up | pass | au1-01-greeter |
| 1.6 | Login as a new user through greetd | pass | au1-02-greeter-1366, au1-10-first-login |
| 1.7 | First-login set-up (theme, icons, fonts, desktop.json, Start) | pass, but the accent stays Fluent blue (A1-7) | au1-10-first-login |

## Step 2: end-to-end walk

| # | Step | Result | Screenshot / note |
|---|---|---|---|
| 2.1 | Greeter at 1366 × 768, wrong password message | pass | au1-03-greeter-typed |
| 2.2 | First login, desktop, taskbar, desktop icons | pass | au1-10-first-login |
| 2.3 | Start: apps, folders, power menu | pass with findings A1-11, A1-12, A1-17 | au1-11-start, au1-12-start-system, au1-13-start-settings-folder, au1-14-start-power |
| 2.4 | Sign out, greeter back, log in again | pass | au1-15-after-signout, au1-16-second-login |
| 2.5 | Quick settings, battery line, power mode tile | pass; tooltip over the card (A1-14) | au1-20-quick, au1-24-quick-after-key |
| 2.6 | Calendar and notifications pop-up | pass | au1-21-calendar |
| 2.7 | Volume key + pop-up (`rig-keys XF86AudioRaiseVolume`) | pass (65 → 70 %) | au1-23-osd-volume, au1-87-volkey |
| 2.8 | Brightness key | not verified (my restarted shell lacked the stand-in's variables) | au1-88-brightkey |
| 2.9 | Sound server restarts while logged in | **fail**, slider gone until a volume key (A1-24) | au1-22-quick-sound |
| 2.10 | Wi-Fi chooser: open and secured network, password, Connect | pass up to the request (password field focused, request sent); "Connecting…" never ends because the stand-in does not change the access point: not verifiable | au1-25-wifi-chooser … au1-30-wifi-later |
| 2.11 | Bluetooth chooser, Connect paired headphones | request sent; no visible result or "Connecting…" state (stand-in or product: not separable) | au1-33-bt-chooser, au1-35-bt-connected |
| 2.12 | Every Settings page once (14 shown; Graphics and Firmware hidden: no second GPU, no fwupd) | pages open; **fail** on Date and time (A1-1, A1-13), findings A1-15, A1-16, A1-26 | au1-40 … au1-41-set-13-about, au1-42-datetime-again |
| 2.13 | Every app opened (Files, Terminal, Text Editor, Images, Calculator, Screenshot, Task Manager, App Centre) | pass; Images empty state A1-18 | au1-50-app-* |
| 2.14 | Files: copy with a name clash, Keep both | pass (`report (2).txt`), wording A1-28 | au1-52-files-conflict, au1-53-files-keepboth |
| 2.15 | Apps opened from Files (text, picture) | pass | au1-54-open-txt, au1-55-open-jpg |
| 2.16 | Desktop icons follow ~/Desktop | pass | au1-53-files-keepboth |
| 2.17 | Print key: screenshot saved, on clipboard, notification | pass; no action on the notification (A1-25) | au1-56-print-notify, au1-57-notify-click |
| 2.18 | Notifications: three toasts, list, Clear all | pass | au1-58-notify-three, au1-59-notify-centre, au1-60-notify-cleared |
| 2.19 | Task view (Super+W) | **fail** the first time: the shell had gone (A1-2); after restarting it, pass | au1-61-taskview, au1-66-taskview-action, au1-68-taskview-retry |
| 2.20 | Task view search, no match | finding A1-19 | au1-69-taskview-search |
| 2.21 | Second desktop | pass | au1-70-new-desktop |
| 2.22 | Alt+Tab, held, Tab again, release | pass | au1-75-alttab-held2, au1-76-alttab-next |
| 2.23 | Taskbar hover preview and peek | pass | au1-78-hover-preview, au1-79-hover-peek |
| 2.24 | Desktop right-click menu, icon right-click menu | pass; no Paste (A1-29) | au1-80-desktop-menu, au1-81-icon-menu |
| 2.25 | Wallpaper change → accent change (Settings > Appearance) | pass (`KiteOS-Accent-A`, #b35f2d from coast.jpg) | au1-82-wallpaper-changed |
| 2.26 | Lock (Super+L), accent and wallpaper on the lock screen, unlock | pass | au1-83-locked, au1-84-lock-typed, au1-85-unlocked |
| 2.27 | Idle lock | swayidle runs with `timeout 300` in Battery saver (600 before); not waited out | |
| 2.28 | Task Manager tabs, Run as administrator, polkit prompt | pass (prompt, password, "Administrator" window); prompt look A1-20 | au1-90-tasks-perf, au1-97-tasks-admin-prompt, au1-98-tasks-as-root |
| 2.29 | .deb opened from the session → App Centre's install dialog | pass | au1-99-deb-handler |
| 2.30 | Default apps (deb, jpeg, text, folders) | pass; no web browser without Brave (expected here) | |
| 2.31 | Idle cost, 60 s, nothing on screen | wayfire 2, kite-shell 5, kite-gestures 0, Xwayland 0 context switches a minute: calm. Memory: A1-21 | |
| 2.32 | Upgrade 1.5.16 → 2.0 (H1's test again) | see "Upgrade path" below | |

### Upgrade path (step 2.32)

Container `kite2-au1-up`, clean trixie: the v1.5.16 package trees built
with that tag's `build-packages.sh` (kite-system 1.2.8, kite-desktop 1.4.8,
kite-chromebook 1.0.2, kite-storage 1.1.4; `kite-docklike` stood in by
Debian's xfce4-docklike-plugin) and installed with XFCE and LightDM; an
account `ayu` with XFCE settings (wallpaper `coast.jpg` in xfconf, keyboard
layout `de`, window keys `chromebook`). Then the 2.0 packages installed the
way kite-update does it (`apt-get install` of the .deb files).

| # | Check | Result |
|---|---|---|
| U1 | 1.5.16 installs, LightDM is the display manager | pass |
| U2 | 2.0 packages install over it | pass, exit 0, no errors |
| U3 | greetd + our greeter become the login screen | pass (drop-in, `default-display-manager`, `display-manager.service`) |
| U4 | XFCE, xfwm4, LightDM stay installed (removed by hand, as documented) | as designed; their sessions (`xfce.desktop`, `xfce-wayland.desktop`) stay too |
| U5 | The transitional kite-desktop 2.0.0 | unpacked, then "completely replaced" by dpkg at once (it has no files): harmless, A1-33 |
| U6 | The XFCE account's wallpaper carried over | pass (`desktop.json` = coast.jpg) |
| U7 | Window-key choice carried over | pass (`kite-shell-config keys` → chromebook) |
| U8 | Keyboard layout `de` carried over | no (`xkb_layout = us`): **known gap** in DESKTOP2.md |
| U9 | Theme after first login | `gtk-theme 'Adwaita'`, but this container had no Fluent theme (the ISO hook installs it): not verified |
| U10 | Boot and login of the upgraded system | not run here (the walk above covers a fresh install) |

## Step 2b: regression inventory against 1.5.16

Sources: `git show v1.5.16:docs/USING.md`, `HANDOFF.md`, `README.md`, the
1.x package trees (`git ls-tree v1.5.16 packages/`) and the old
`xfce4-power-manager.xml` defaults; there are no release notes at that tag.
"Seen" = checked live in `kite2-au1`; "static" = read in the tree only.

| Feature (1.5.16) | 2.0 | Verdict | How checked |
|---|---|---|---|
| Battery saver / Balanced / Best performance | kite-power unchanged; Settings > Battery segmented control; quick-settings tile | same | seen (au1-41-set-05-battery, au1-20-quick) |
| The power-mode slider | three-way control + tile (no slider) | same (different control) | seen |
| Charge limit | Settings > Battery switch when the controller offers it | same | static (stand-in has none) |
| Panel self refresh, idle devices, thermald, keyboard backlight | kite-power unchanged | same | static |
| Sleep cost record | hook unchanged, row in Settings > Battery | same | static |
| Hibernation, the lid, lid after hibernate | unchanged; swayidle locks before sleep | same | static + swayidle args seen |
| **Hibernate after 30 min idle on battery** | nothing does it | **missing** (A1-4) | static; USING.md still promises it |
| **Power button asks** (xfpm action 3) | logind default: power off at once | **worse** (A1-3) | static |
| **Screen dims on battery after 2 min; screen off 5 min battery / 10 min mains** | one screen-off time, no dimming | **worse** (A1-5) | seen (Settings > Battery) + static |
| Secure Boot handling | unchanged | same | static |
| kite-update | `NEEDED_BY` brings kite-shell and the plug-ins | same / better | static + upgrade test |
| kite-drivers | Settings > Drivers; the launcher is XFCE-only | same (launcher hidden, A1-9) | seen (au1-41-set-12-drivers) |
| App Centre, external-disk choice, .deb handler | same code in the new look | same / better | seen (au1-50-app-kite-apps, au1-99-deb-handler) |
| kite-storage | unchanged | same | static |
| Brave's hardware-video wrapper and policy | moved byte-identical; no Wayland flags | not verified (A1-31) | static |
| Accent from the wallpaper: desktop | follows a wallpaper change; **not applied at login** | **worse** (A1-7) | seen |
| Accent: lock and login | lock uses it; login via kite-login-theme | same | seen (au1-84) / static |
| Vivid colours (kite-vivid) | none on Wayland | missing, **known gap** | static |
| Wallpapers and login backgrounds | 12 + 3, Settings | same | seen (au1-41-set-04, au1-41-set-09) |
| Avatars and Your account | 8 avatars, Settings > Your account | same; three different default pictures (A1-12) | seen |
| Start: arrangement, folders, recent, search | in the shell; folders and search seen | same / better | seen (au1-11, au1-12, au1-13) |
| Start: drag to arrange | code present | not verified | |
| Alt+Tab | compositor plug-in, live previews | better | seen |
| Task view | scale + search + desktops | better | seen |
| Three-finger gestures | kite-gestures service, shell answers | not verified (no touchpad) | static |
| Window guard | kite-place | same (rule 1) | static |
| Desktop kept in memory under pressure | gone | missing, **known gap**; made worse by A1-6 | static + earlyoom args seen |
| Taskbar pop-up with previews, hover peek | kite-peek | same / better | seen |
| Web apps on their own buttons | taskbar matching | not verified (no Brave) | static |
| "New window" first in the menu | first item | same | static |
| Notifications | own server, centre, Clear all | better | seen |
| Lock screen picture | kite-lock, softened wallpaper | better | seen |
| Idle lock | swayidle, 5/10 min by power mode | same / better | seen (args) |
| Chromebook keys (keyd) | kite-chromebook unchanged | same | static |
| Window keys (Chromebook / standard) | wayfire-*.ini; `~/.config/kite/keys` shared | same; Ctrl+Shift+W and Super+R gone (A1-10) | seen (Settings > Keyboard) + static |
| Brightness/volume keys and pop-up | shell OSD | same / better | seen (volume) |
| Print key | kite-screenshot | same | seen |
| Task Manager, every tab, run as administrator | ported | same | seen |
| Screen scale | kite-scale (Wayfire) + Settings | same | static (virtual screen) |
| 60 Hz in Battery saver | shell watcher + Settings | same | static (60 Hz screen only) |
| Finger and face sign-in | Settings > Sign-in options | same | seen (states only) |
| Graphics and firmware pages | hidden here (no second GPU, no fwupd) | same | static |
| Installer steps | displaymanager → shellprocess `kite-login` | same | static |
| Live session | greetd `initial_session`, no idle lock | same | static |
| Keyring at first login | `gkr-pam: unlocked login keyring` | same | seen (journal) |
| Window shadows (picom) | none for apps with compositor title bars | **worse** (A1-8) | seen (au1-97) |
| Window animations | kite-animate | same / better | static (software GL) |
| `kite-layout desktop` reset | gone | **missing** (A1-10) | static |
| Animation opt-outs (`ANIMATIONS`, `ANIMATIONS_ON_BATTERY`) | gone; USING.md still documents them | **missing** (A1-10, A1-27) | static |
| blueman (send a file to a phone) | gone | **missing** (A1-10) | static |
| VPN, static IP | "Advanced Network Configuration" in Start's Settings folder | same | seen (au1-13) |
| Keyboard layout of an XFCE account | not carried over | missing, **known gap** | upgrade test |
| Resource report labels | still XFCE/Xorg/lightdm | worse, cosmetic (A1-32) | static |

**Better than 1.5.16, for the owner:** lock screen (big clock, picture,
battery, accent); notifications centre with Clear all; quick settings with
Wi-Fi, Bluetooth and output choosers inside the card; Task view with search
and several desktops; Alt+Tab with live pictures; desktop icons and both
right-click menus; the Files clash dialog with sizes and dates; every setting
in one Settings window; .deb install dialog in the new look; idle wake-ups
of the shell and compositor are low (2 and 5 a minute, nothing on screen).

## Findings

| ID | Rule | Severity | What | Where | Screenshot | Proposed fix |
|---|---|---|---|---|---|---|
| A1-1 | Flow; states | **blocker** | Settings > Date and time can never change the time zone, automatic time or the date on an installed system: the proxy is made with `DO_NOT_AUTO_START`, but `systemd-timedated` is started on demand only and exits after 30 s, so the page says "The time service (timedated) is not running" and greys every control. Seen after timedated had exited. | `kitesettings/pages/datetime.py:83` | au1-42-datetime-again | Drop `DO_NOT_AUTO_START` (bus activation costs nothing until asked); say "not available" only when activation fails. Same check for any other on-demand service. |
| A1-2 | Fluid; resilience | **blocker** | During the walk `kite-shell` disappeared (no taskbar, no wallpaper, no Start, no notifications; the dark compositor background showed) and nothing restarted it: the session is unusable until sign-out. No traceback anywhere (its stderr is mixed into the compositor's log and nothing was there): a native crash or a kill. Not reproduced in a second try. | `kite-autostart`, `kite-shell` | au1-61-taskview, au1-66-taskview-action | Restart the shell when it exits unexpectedly (with a back-off, as Windows restarts Explorer); give it its own log (`~/.local/state/kite/shell.log`) with `faulthandler` on so the next crash leaves a trace. |
| A1-3 | Regression | **blocker** | The power button now powers off at once (logind's default). 1.x asked (`power-button-action 3`). Nothing in the tree sets `HandlePowerKey` or binds `KEY_POWER`. | none (missing) | (static; the rig has no power key) | logind drop-in `HandlePowerKey=ignore` + a Wayfire binding for `KEY_POWER` that opens the power menu, or `HandlePowerKey=suspend` like most laptops. |
| A1-4 | Regression; battery | **blocker** | 30 minutes idle on battery no longer hibernates (1.x: `inactivity-on-battery 30`, hibernate). `docs/USING.md:112` still promises it. | `kite-idle`, `docs/USING.md` | (static) | swayidle `timeout 1800` running `systemctl hibernate` when `/run/kite/power` is not `ac`/`full` and logind can hibernate; or correct the doc if the owner drops it. |
| A1-5 | Regression; battery | **blocker** (regression rule) | No dimming on battery (1.x: after 120 s) and one screen-off time for battery and mains (1.x: 5 min / 10 min). | `kite-idle`, `wayfire.ini [idle]`, `pages/battery.py` | au1-41-set-05-battery | swayidle step that lowers the backlight through `kiteshell.media` on battery; a second screen-off time for mains. |
| A1-6 | Regression; battery first (4 GB Chromebook) | **blocker** | earlyoom's `--avoid` still names `Xorg|xfwm4|picom|xfce4-session|xfce4-panel|lightdm`: under memory pressure it may kill wayfire (the whole session), kite-shell, greetd, cage, Xwayland or kite-lock. Seen in the running earlyoom's command line. | `kite-system/usr/lib/systemd/system/earlyoom.service.d/kite.conf` | (journal) | `--avoid '^(wayfire|kite-shell|Xwayland|greetd|cage|kite-lock|kite-greeter|systemd|pipewire|wireplumber|keyd)$'`; bump kite-system. |
| A1-7 | Regression; colour | **blocker** (regression rule) | The accent is not taken from the wallpaper at login: a new account stays on Fluent blue (#1a73e8) instead of Bloom's #2760f2 until the wallpaper is changed once; an upgraded account with another wallpaper is further off. 1.x ran kite-accent at every login. | `kite-shell-init` ("every login: nothing"), `kiteshell/wallpaper.py` | au1-10-first-login, au1-11-start | Run `kite-accent` (it does nothing if unchanged) once at shell start. |
| A1-8 | Regression; one design | **blocker** (regression rule) | Windows with the compositor's title bar (polkit prompt, X11 and Qt apps) have no shadow; picom gave every window one in 1.x. | `compositor/kite-wayfire/src/kite-decor.cpp` ("There is no shadow") | au1-97-tasks-admin-prompt | A soft shadow in kite-decor, matching the CSD apps' look. |
| A1-9 | Regression | should | The Drivers launcher has `OnlyShowIn=XFCE;` and never shows (Settings > Drivers works). | `kite-system/usr/share/applications/kite-drivers.desktop:9` | | Drop the line, or `NoDisplay=true` if Settings is the only way in. |
| A1-10 | Regression (small, candidates for owner acceptance) | **blocker** (regression rule) | Gone without replacement: `kite-layout desktop` (put the desktop back), the animation opt-outs, blueman's "send a file" and adapter manager, the Chromebook close key Ctrl+Shift+W and Super+R (app finder). | `wayfire-chromebook.ini`, `kite-shell-config`, ISO lists | (static) | Owner decides per item; at least a "Reset the desktop" button in Settings > Appearance and Ctrl+Shift+W in the Chromebook set. |
| A1-11 | 18 one design; 10 nothing crowded | should | Start shows two entries named "Settings" (the app and the folder). | `kiteshell/start.py` (`FOLDERS`) | au1-11-start | Rename the folder ("System settings" or "Tools"), or put Settings inside it. |
| A1-12 | 18 one design | should | Three different default account pictures: greeter and lock a silhouette, Start a purple person, Settings > Your account an empty grey disc. | `kite-greeter`, `kitelock`, `kiteshell/start.py`, `pages/users.py` | au1-02-greeter-1366, au1-11-start, au1-41-set-09-users | One default picture from one helper, used by all four. |
| A1-13 | Flow | should | Date and time shows "5:52 PM" on first open although 24-hour is on (the panel says 17:52): `tick()` runs before the switch is set. | `pages/datetime.py:75-80` | au1-41-set-08-datetime | Set the switch first, then `tick()`. |
| A1-14 | 5 quick settings | should | The tray button's tooltip stays on top of the open quick-settings card and covers the battery line. | `kiteshell/panel.py` / `quick.py` | au1-20-quick | Hide and suppress the tooltip while its pop-up is open (Windows does). |
| A1-15 | Wording; one design | should | About says "Debian GNU/Linux 13 (trixie)" as the title and "KiteOS version 13 (trixie)"; no KiteOS logo. The package list breaks inside a name ("kite-" / "system"). | `pages/about.py:20`, `sysinfo.py` | au1-41-set-13-about | KiteOS name and version from kite-shell/kite-system (2.0); Debian on its own row; ship `distributor-logo-kite`; wrap at commas. |
| A1-16 | Flow; safety | should | Settings > Apps > Start-up apps lists plumbing (PolicyKit Authentication Agent "for the MATE Desktop", Print Queue Applet, User folders update); switching the polkit agent off breaks every password prompt. | `pages/apps.py` | au1-41-set-11-apps | Hide system autostarts (polkit agent, xdg-user-dirs, keyring) as Windows does. |
| A1-17 | Flow | should | Start's power menu always offers Hibernate (and Sleep); under Secure Boot the kernel refuses hibernation, so the click does nothing visible. | `kiteshell/start.py:69-76` | au1-14-start-power | Ask logind `CanHibernate`/`CanSuspend` when the menu opens. |
| A1-18 | States (empty) | should | Images opened with no picture: a blank window and a stray empty white chip at the top right, no "Open a picture" state. | `kite-images` | au1-50-app-kite-images | Empty state with an Open button; hide the zoom chip until a picture is shown. |
| A1-19 | 14 Task view | should | Task view search says "No matches" while still showing the last matching window. | `kiteshell/taskview.py` | au1-69-taskview-search | With no match show none (or all, dimmed) and say so. |
| A1-20 | 13, 18 one design | should | The password prompt is MATE's: compositor title bar "Authenticate", generic wording ("An application is attempting…"), blank square taskbar icon. | `mate-polkit` (ISO list) | au1-97-tasks-admin-prompt | Give its window an app id/icon mapping and our dialog style, or a small KiteOS polkit agent later. |
| A1-21 | Light; battery first | should | Always resident after login: Xwayland (62 MB, no X11 app open), polkit agent (40 MB), printer applet `applet.py` (39 MB). On the 4 GB Chromebook that is about 140 MB. | `wayfire.ini` (xwayland), autostart | (ps) | Start XWayland lazily if Wayfire allows it; skip the printer applet autostart (`autostart-skip`). |
| A1-22 | Light | nice | The greeter's user `_greetd` gets a full user session: PipeWire, WirePlumber, pipewire-pulse, gvfsd. | greetd PAM / user units | (ps at the greeter) | Mask the user audio units for `_greetd` (`systemctl --global` exception or a drop-in conditioned on the user). |
| A1-23 | Flow | nice | A pop-up (quick settings) stays open over a window that opens from elsewhere (seen with `kite-settings` started while it was open). | `kiteshell/popup.py` | au1-40-settings-network | Close pop-ups when another toplevel gets focus. |
| A1-24 | States; resilience | nice | After the sound server restarts, the volume slider vanishes and the tray shows "no sound" until a volume key is pressed; opening quick settings does not look again. | `kiteshell/media.py:357-381` | au1-22-quick-sound | Call `_usable()`/refresh when quick settings or the tray opens. |
| A1-25 | Flow | nice | The screenshot notification has no action: clicking it does not open the picture or its folder. | `kite-screenshot:24` | au1-57-notify-click | `--action=default=Open` opening the picture (Windows opens it). |
| A1-26 | Wording | nice | Drivers page repeats itself in command-line words ("No firmware list found… run this again"). | `pages/drivers.py` | au1-41-set-12-drivers | Show only the card's sentence. |
| A1-27 | Docs | should | USING.md still documents `kite-layout keys`, `ANIMATIONS_ON_BATTERY`, 30-minute hibernate. | `docs/USING.md:49,112,216` | | Update with the fixes above. |
| A1-28 | Wording | nice | Files clash dialog: "report.txt · clash 1" and "Do the same for the other clashes" with one clash. | `kitefiles` | au1-52-files-conflict | "1 of 1"; hide the check box for a single clash. |
| A1-29 | 17 desktop | nice | The desktop menu has no Paste after a copy. | `kiteshell/desktop.py` | au1-80-desktop-menu | Paste (greyed when the clipboard has no files). |
| A1-30 | Wording | nice | kite-shell's postinst ends with "To go back: sudo kite-session-switch x11" on systems with no X11 session. | `kite-session-switch` / `DEBIAN/postinst` | (install log) | Print the hint only when LightDM is installed. |
| A1-31 | Regression risk | not verified | Brave gets no Wayland flags (the session exports only `ELECTRON_OZONE_PLATFORM_HINT`), so it may run under XWayland; hardware video decode and web-app buttons unproven. | `etc/kite/brave-flags.conf` | | Check `brave://gpu` on the device; add `--ozone-platform-hint=auto` if XWayland. |
| A1-32 | Wording | nice | `kite-resource-report` groups still say XFCE/Xorg/lightdm; `kite-power tune_refresh()` still looks for X11 sessions (dead code). | `kite-system` | | Rename the groups; drop or document the dead path. |

| A1-33 | Packaging | nice | On upgrade, dpkg drops the empty transitional kite-desktop 2.0.0 straight away ("completely replaced"), so nothing later says the move happened. Harmless today. | `packages/kite-desktop/DEBIAN` | (upgrade log) | Leave it, or ship one doc file in it so it stays until the user removes it. |

Counts: **blocker 9** (A1-1 … A1-8, A1-10; four of them only by the
regression rule, with small impact: A1-5, A1-7, A1-8, A1-10), **should 13** (A1-9, A1-11 … A1-21, A1-27),
**nice 10**, **not verified 1** (A1-31).

Containers `kite2-au1`, `kite2-au1-setup`, `kite2-au1-build`, `kite2-au1-up`
and the image `kite2-au1-img` were removed at the end.

Not counted as findings (rig artefacts): wtype losing a first character;
the Wi-Fi stand-in never changing its access point; apps started from outside
the logind session getting a text polkit agent; `keyd` and
`kite-hibernate-firstboot` failing in a container.
