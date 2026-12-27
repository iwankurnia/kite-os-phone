# KiteOS desktop 2: our own desktop on Wayland

Branch `v2.x` (owner's request, 2026-12-01: "build our own desktop
env so everything is more fluid ... our own window compositor, login and lock
screen ... our own settings app"). This file is the design, the contract
between the parts, and the hand-off. Read it with [HANDOFF.md](HANDOFF.md).

## What it is

A second session, **KiteOS (Wayland)**, in a new package **kite-shell**. The
XFCE/X11 session in kite-desktop is left exactly as it is, so an installed
computer loses nothing: the new session is chosen at the login screen (or with
`sudo kite-session-switch`), and the old one stays as the way back.

| Part | What | Where |
|---|---|---|
| Compositor | **Wayfire 0.9** (Debian's), configured and themed by KiteOS. Not written from scratch: it owns the hard parts (monitors, XWayland, GPUs, input). One process in place of Xorg + xfwm4 + picom | `/usr/share/kite/shell/wayfire.ini`, `kite-shell-config` |
| Session | Environment, per-user set-up, compositor start, autostart | `/usr/lib/kite/shell/kite-session`, `kite-autostart`, `/usr/share/wayland-sessions/kite.desktop` |
| Shell | **One process**: taskbar, tray, clock and calendar, quick settings, notifications, volume/brightness pop-up, wallpaper | `/usr/lib/kite/shell/kite-shell` + `kiteshell/*.py` |
| Start | KiteOS Start, moved to a layer-shell surface | `/usr/lib/kite/shell/kite-start` |
| Lock screen | Our own, on the `ext-session-lock-v1` protocol (the compositor keeps the screen covered if the locker dies) | `/usr/lib/kite/shell/kite-lock` |
| Login screen | Our own greeter for greetd, shown by `cage` | `/usr/lib/kite/shell/kite-greeter`, `/usr/share/kite/shell/greetd.toml` |
| Settings | Our own, one window, one page per subject | `/usr/lib/kite/shell/kite-settings` + `kitesettings/pages/*.py` |

kite-shell **depends on kite-desktop** for now and reuses its wallpapers,
avatars, icons, Task Manager, Brave wrapper and the accent colour code. When
the Wayland session is the default, the X11-only pieces can leave kite-desktop.

## Rules for every part

- **Python 3 + GTK 3**, like the rest of KiteOS (`python3-gi`), with
  `GtkLayerShell` (`gir1.2-gtklayershell-0.1`), `GtkSessionLock`
  (`gir1.2-gtksessionlock-0.1`) and `Libxfce4windowing`
  (`gir1.2-libxfce4windowing-0.0`, the window list). All are in Debian 13.
  No pip, no compiled code, no new daemon that Debian does not ship.
- **Never import GdkX11, Wnck, or call xprop/xrandr/xfconf-query/wmctrl** in
  kite-shell. Theme, icons and fonts are read from GSettings
  (`org.gnome.desktop.interface`) and `~/.config/gtk-3.0/settings.ini`.
- **Battery first** (CLAUDE.md): wait for events (D-Bus signals, Gio monitors,
  the compositor's protocols); no timer that fires while nothing is shown,
  except the clock, which wakes once a minute on the minute. A page or pop-up
  listens only while it is on screen. Say in your report what runs while idle.
- **Light**: the shell is one process. Do not add a process per feature.
- **Look**: Fluent-Light with the user's accent (`@theme_selected_bg_color`,
  `@theme_bg_color`, `@theme_fg_color`, `@borders`: never a fixed blue), Inter,
  KiteOS icons, symbolic icons in bars. Cards have an 8 px radius and a
  1 px `@borders` line. Animations are short (150 ms or less) and calm: fade,
  small slide or zoom; nothing bounces.
- **Many computers**: no monitor names, no fixed 1366 x 768, no assumption of a
  battery, Wi-Fi, Bluetooth or a touchpad. A part hides what the computer
  lacks. Everything must be usable at 1366 x 768 (the Chromebook) and scale 1.
- British English in UI text, comments and docs.
- Every program has `--help`, runs without the others, and exits cleanly on
  SIGTERM. Programs that stay in memory are single-instance through
  `Gtk.Application` ids (`org.kiteos.Shell`, `org.kiteos.Start`,
  `org.kiteos.Lock`, `org.kiteos.Settings`) and expose GActions other parts
  call with `gdbus call ... org.gtk.Actions.Activate`.
- Data code is separate from GTK code where it can be, so it is tested without
  a screen (`tests/test-shell.sh` runs `python3 -m pytest tests/shell`).

## Contracts between the parts

- **Layer-shell namespaces** (the compositor's rules match on them):
  `kite-wallpaper` (background), `kite-panel` (bottom, exclusive zone = its
  height, 40 px), `kite-popup` (calendar, quick settings, tray menus' cards),
  `kite-start`, `kite-notify`, `kite-osd`, `kite-taskview`, `kite-greeter`,
  and `kite-dialog` (the shell's system dialogs, `kiteshell/sysdialog.py`:
  the power button's choices, a network's password; overlay layer, a card
  over the dimmed screen in use, takes the keyboard while open).
- **The main screen** (Windows' "Make this my main display"): the taskbar,
  Start, notifications, the volume pop-up and the desktop icons are on it.
  Settings > Display saves it as `kite-shell-config set kite-shell
  main_output NAME` (the output's connector name); without a choice, or
  when that screen is off or gone, it is the compositor's first output.
  Shell parts ask `kiteshell.screens.main_monitor()` and
  `screens.watch(callback)` (one Gio file monitor on shell.ini for the whole
  shell; GTK's monitors are matched to the compositor's outputs by position,
  since GTK 3 on Wayland does not tell the connector).
- **How two screens are used** has one implementation,
  `kitesettings/arrange.py`: Settings > Display and Super+P
  (`kiteshell/project.py`) both go through it. The built-in screen always
  counts as the first. `kiteshell/lid.py` has the rules for the closed lid
  and sees to it that a screen is on when the only one in use goes (notes:
  `~/.local/state/kite/lid-output.json`, `only-screen.json`); shell.ini
  `screen_side` is the side chosen last (`right`, `left`, `above`, `below`), for a
  screen not seen before; `~/.config/kite/screen-places.json` has the side of every
  screen seen (maker, model and serial number, else its connector).
- **Pop-ups close** on Escape, on a click outside and when another pop-up
  opens. The shell's are opened by the panel; from outside:
  `gdbus call --session --dest org.kiteos.Shell --object-path /org/kiteos/Shell --method org.gtk.Actions.Activate NAME [] {}`
  with NAME one of `quick-settings`, `calendar`, `close-popups`.
- **OSD**: `kite-shell` actions `volume-up`, `volume-down`, `volume-mute`,
  `mic-mute`, `brightness-up`, `brightness-down` change the value AND show the
  pop-up; the compositor's keys call them through `/usr/bin/kite-shell-action NAME`.
- **Lock**: `/usr/bin/kite-lock` locks now and returns once the screen is
  covered (so `swayidle before-sleep` can wait for it).
- **Settings**: `/usr/bin/kite-settings [PAGE]` opens the window on a page
  (`network`, `vpn`, `bluetooth`, `printers`, `display`, `graphics`,
  `sound`, `notifications`, `appearance`, `battery`, `keyboard`,
  `touchpad`, `datetime`, `users`, `signin`, `apps`, `backup`, `drivers`,
  `firmware`, `about`; `kite-settings --list` prints them). Page `battery`
  is titled "Power" in the side bar.
- **Keys** (wayfire.ini `[command]`, the shell's actions through
  `kite-shell-action NAME`): a tap of Super on its own opens Start (fires on
  release when no other key came between, within `[input]
  modifier_binding_timeout`), as do Super+Space and Super+R (Windows' Run:
  Start, ready to type); Super+A quick settings, Super+N notifications and
  the calendar, Super+T the taskbar on the keyboard (arrows, Enter, Escape),
  Super+W or Super+Tab Task view, Ctrl+Super+Left/Right/D/F4 desktops, Super+L lock,
  Super+E Files, Super+I Settings, Ctrl+Alt+T Terminal, Ctrl+Shift+Esc Task
  Manager, Print and Shift+Print screenshots.
- **Compositor settings** (keys, touchpad, displays, animations): never edit
  `wayfire.ini` by hand from a part. Call
  `kite-shell-config set SECTION KEY VALUE` / `get` / `unset`; it writes the
  user's choices to `~/.config/kite/shell.ini` and rebuilds
  `~/.config/kite/wayfire.ini` (base file + choices), which Wayfire reloads at
  once. The section `kite-shell` holds the shell's own choices
  (`main_output`): kept in shell.ini, answered by `get`, never written to
  wayfire.ini. Your own keyboard shortcuts go through
  `kite-shell-config shortcut list|add|set|remove` (kept in
  `~/.config/kite/shortcuts.json`, built into `[command]` as
  `binding_own_N`/`command_own_N`), the accent colour and text scale the
  compositor's cards follow through `kite-shell-config look ACCENT [SCALE]`
  (`~/.config/kite/look.ini`, written by the shell).
- **Compositor actions**: `kite-wf call METHOD [JSON]` talks to Wayfire's IPC
  socket (`scale/toggle`, `wm-actions/toggle_showdesktop`, `window-rules/list-views` ...).
  KiteOS's plug-ins add their own: `kite-peek/*` (hover previews),
  `kite-keyboard/state|set|next|watch` (the keyboard layout in use, by
  event; the taskbar's "ENG" follows it and a click switches to the next).
- **Files of the account** (`~/.config/kite/`, each written whole and renamed
  into place, each read by its user through a Gio file monitor or when
  needed, never polled):

  | File | Written by | Read by | What |
  |---|---|---|---|
  | `shell.ini` | `kite-shell-config` | the same; kiteshell/shellconf.py (the shell's one watch) | compositor choices; `[kite-shell]` keys below |
  | ↳ `[kite-shell] main_output` | Settings > Display | kiteshell.screens | the main screen (connector name) |
  | ↳ `flight_mode`, `flight_restore` | `kite-shell-action flight-mode on\|off\|toggle` (Settings, the quick-settings tile; without the shell `python3 -m kiteshell.flight`) | the taskbar (a plane in the quick-settings pill), the tile | `true`/`false`; the radios to switch back on (`wifi,wwan,bluetooth,rfkill-KIND`, `none`). On: NM WirelessEnabled/WwanEnabled false, BlueZ Powered false (rfkill soft block where NM or BlueZ is missing); Wi-Fi and Bluetooth may be switched on again one by one while it stays on; off: only the noted radios come back |
  | ↳ `reduce_motion` | Settings | `kite-shell-config build` ([kite-animate] reduce_motion, fades for the stock animate, Task view 100 ms, desktop switch a cut); kiteshell/motion.py (pop-ups, Start, cards, quick settings' pages: fades only) | `true`/`false` |
  | ↳ `taskbar_autohide` | Settings | kiteshell/panel.py, autohide.py | `false`; `true` (Windows' auto-hide: away when the pointer leaves, back from a 2 px strip at the bottom edge, 8 px after 120 ms where another screen lies below; stays up while a pop-up, Start, a menu, Super+T or notification cards hold it); `overlap` (hides only while the focused window covers its place); `maximized` (2026-12-10: hides while the focused window is maximised or full screen; keeps its 40 px zone like `false` until any window on its screen's desktop is maximised or full screen, so those never resize at a change of focus). Settings: a drop-down, Never / Always / When a window covers it / When a window is maximised. A swipe up from a touch screen's bottom edge brings a hidden bar up for 3 s after the last touch (with the bar up the swipe opens Task view). Pop-ups, Start, cards keep the bar's 40 px free while it has no zone |
  | ↳ `taskbar_size` | Settings > Appearance > Taskbar ("Taskbar size", a slider) | kiteshell/panel.py (live, through the shell's one watch) | the desktop layout's taskbar height in px, 32 to 72 (2026-12-16; unset or unreadable: 40). Icons, buttons, marks, clock, tray and quick-settings icons follow (`bar_metrics`); text too large for it makes the bar as high as the clock needs. Reset the desktop clears it. The tablet layout's dock has its own `dock_size` |
  | ↳ `battery_percentage` | Settings > Battery ("Show battery percentage") | kiteshell/panel.py, statusbar.py (live, through the shell's one watch) | `true`: the charge ("87 %") beside the battery's icon, on the taskbar and on the tablet layout's status bar; unset or `false` (default, 2026-12-16): the icon alone. Nothing without a battery. Reset the desktop clears it |
  | ↳ `dock_autohide` | Settings | kiteshell/panel.py, autohide.py | the same values as `taskbar_autohide`, for the tablet layout's dock (2026-12-14: its own choice, Settings > Appearance > Hide the dock). Unset or empty: the dock hides as the taskbar does (the behaviour before the split). Reset the desktop clears it |
  | ↳ `layout` | the Layout tile in Quick settings (its › chooser, or a click: the other layout) | kiteshell/tabletlayout.py (through the shell's one watch) | `auto` (missing or unknown: tablet mode decides), `desktop` (the desktop layout, also in tablet mode) or `tablet` (the tablet layout, also with a keyboard); 2026-12-14. `kite-shell-action tablet-layout` keeps the other layout than the one in force. Reset the desktop clears it |
  | ↳ `taskbar_all_desktops` | Settings > Appearance > Taskbar ("Show taskbar apps on") | kiteshell/taskbar.py (live, through the shell's one watch) | `true` (default, Windows 11's "All desktops": apps with windows on any desktop have buttons; one whose windows are all elsewhere has a shorter, fainter line, its click goes to that desktop, the hover previews and the right-click list show every desktop's windows, the list with the desktop's name); `false`: only the desktop on screen |
  | ↳ `wallpaper_<OUTPUT>`, `wallpaper_fit`, `wallpaper_fit_<OUTPUT>` | Settings > Appearance | kiteshell/wallpaper.py | a picture for one screen (else desktop.json's); `fill` (default), `fit`, `stretch`, `centre`, `tile`, for every screen or one |
  | ↳ `slideshow_folder`, `slideshow_minutes` | Settings > Appearance | kiteshell/wallpaper.py | pictures in name order on every screen without its own; one timer at the interval (0: off), none in Battery saver, the change waits for the screen to be on and unlocked; the accent stays desktop.json's picture's |
  | ↳ `date_order` | Settings > Region and language (`kitesettings/locales.py` `set_date_order`) | kiteshell/clock.py (to wire: the short date under the time) | `dmy` (default, 02/12/2026), `mdy` (12/02/2026), `ymd` (2026-12-02). 12 or 24 hours stays GSettings `org.gnome.desktop.interface clock-format` |
  | ↳ `week_start` | Settings > Region and language | kiteshell/clock.py (the calendar, live) | unset (as the region has it), `monday`, `sunday`, `saturday` |
  | ↳ `theme_mode` | `kite-shell-config mode light\|dark\|mixed` (= `set kite-shell theme_mode X`; Settings > Appearance "Choose your mode", the quick-settings tile through `kite-shell-action theme-mode light\|dark\|mixed\|toggle\|cycle`) | kiteshell/thememode.py; `kite-shell-config build` (the compositor's colours); kite-accent (the apps' theme and colour scheme) | `light` (default, also when missing), `dark`, `mixed`. See "Dark and mixed modes" |
  | ↳ `theme_shell` | written with `theme_mode`, never on its own | the shell and Kite apps (agent B's kitetheme.py, through the shell's one watch) | `light` or `dark` (dark in dark and mixed mode): how the shell, Start, quick settings, notifications and title bars are drawn |
  | ↳ `theme_last_dark` | written with a dark choice | the tile's click (`toggle`) | `dark` (default) or `mixed`: the dark choice a click on the tile goes back to |
  | ↳ `clipboard_history` | Settings > Keyboard > Clipboard history; the switch in the head of the Super+V card | kiteshell/cliphist.py (through the shell's one watch) | `true`: one `wl-paste --watch kite-clipboard-hook` keeps the last 25 texts and PNG pictures in `$XDG_RUNTIME_DIR/kite/clipboard/items`; missing or `false`: off, and turning it off clears them (2026-12-19) |
  | ↳ `search_index` | Settings > Search (on/off) | kiteshell/indexer.py (through the shell's one watch) | missing or `true` (default): the file indexer (LocalSearch, tracker-extract) starts 30 s after sign-in and pauses in Battery saver; `false`: it is stopped and Start shows no Files section (2026-12-20, KiteOS 2.7.0) |
  | `kite-shell-config reset-desktop` | Settings | (a command) | puts back: taskbar pins (`taskbar.json`) and alignment, auto-hide, all desktops' apps, desktop icon places, Start's pins and folders (`start.json`), the wallpaper (desktop.json's, per screen, fit, slideshow) and the accent from it (a chosen accent goes), Fluent-Light and the KiteOS icons, light mode (`theme_mode`, `theme_shell` go; `theme_last_dark` stays), one desktop (windows move to the first); then `kite-shell-action restart`. Files, apps' settings, the main screen, flight mode and reduce motion stay |
  | `wayfire.ini` | `kite-shell-config build` | Wayfire | the built file: never edit |
  | `look.ini` | `kite-shell-config look` (the shell, on an accent or text-scale change) | `kite-shell-config build` | `[kite-look] accent, scale` as the shell sent them (kept out of wayfire.ini) and the compositor cards' accent and fonts made from them; build makes them again for the mode, so in dark and mixed mode the compositor gets the dark-base accent |
  | `accent`, `accent.lock` | kite-accent | kite-accent | the accent, mode and picture last applied (`#rrggbb MODE PICTURE`): nothing is written again while they are the same; the lock keeps two runs (wallpaper watch, Settings, a mode change) from writing at once |
  | `shortcuts.json` | `kite-shell-config shortcut` (Settings > Keyboard) | `kite-shell-config build` | your own shortcuts |
  | `idle.conf` | Settings > Power | `kite-idle`, `kite-idle-sleep`, kiteshell/power.py | `KEY=SECONDS` (0 never): `LOCK_AFTER`, `DIM_ON_BATTERY`, `SLEEP_ON_BATTERY`, `SLEEP_PLUGGED_IN`, `SCREEN_OFF_ON_BATTERY`, `SCREEN_OFF_PLUGGED_IN` (the shell gives the compositor's `dpms_timeout` the one for the power source in force) |
  | `buttons.conf` | Settings > Power | kiteshell/power.py | `POWER_BUTTON`, `POWER_TWICE`, `POWER_HOLD` (ask, sleep, hibernate, poweroff, lock, nothing), `LID_CLOSE`; `POWER_TWICE_SEEN=yes` and `POWER_HOLD_SEEN=yes` written by the shell once the button passed on two quick presses and reported a hold |
  | `notifications.conf` | the shell (an app's first notification), Settings > Notifications | kiteshell/notify.py | one app per line, tab-separated: on or off, name, icon (kiteshell/notifyprefs.py); off = not shown at all, not kept in the list |
  | `notifications.json` | the shell | the shell | Do not disturb |
  | `desktop.json`, `taskbar.json`, `start.json` | Settings, the shell | the shell | wallpaper and taskbar alignment, pins, Start's layout |
  | `locale.conf` | Settings > Region and language | `kite-session` at sign-in (to wire: `set -a; . file; set +a` before Wayfire) | `LANG=` your language; `LC_TIME`, `LC_NUMERIC`, `LC_MONETARY`, `LC_MEASUREMENT`, `LC_PAPER` = your formats; any language Debian knows; one that is not in `locale -a` is made ready first by `/usr/lib/kite/kite-language` (root, polkit org.kiteos.language), which also writes the whole computer's, `/etc/locale.conf` (`/etc/default/locale` is Debian's link to it) |
  | `picture` | Settings > Your account | the same | which of KiteOS's pictures `~/.face` was made from (the picker marks it) |
  | `backup.json` | Settings > Backup | `kite-backup` (kiteshell/backupengine.py), kiteshell/backup.py | where the home folder is backed up: `uuid` + `subpath` (a drive, found by its filesystem UUID wherever it is mounted) or `folder` (a place that is always there); `label`; `auto` (default true: a backup starts when the drive is mounted, after sign-in and after a wake, if the last good one is over a day old and Battery saver is off). What happened is in `~/.local/state/kite/backup.json`; the run's progress in `$XDG_RUNTIME_DIR/kite/backup-progress` |
  | `backup-exclude` | you (optional) | `kite-backup` | more rsync exclude patterns, as `/usr/share/kite/backup/excludes` |

- **The shell's guard**: `kite-autostart` runs
  `/usr/lib/kite/shell/kite-shell-guard`, which runs `kite-shell` and starts
  it again after a crash (at once three times a minute, then backing off to
  60 s); output in `~/.cache/kite/shell.log`, crashes in
  `~/.cache/kite/shell-crash.log`. A sleeping `sh` in wait(2): no cost.
- **Power state**: `/run/kite/power` (`saving`, `balanced`, `ac`, `full`) and
  `kite-power` (kite-system) are the only source; pkexec with the polkit
  actions that already exist.

### Dark and mixed modes (owner, 2026-12-02)

"Add support for dark mode; dark mode should also apply to non-Kite apps;
accent colour should apply in dark mode as well but use dark as the base for
the accent colour. Also add a mixed mode ... (title bar, Start menu, taskbar
and other window elements dark while the app screen itself stays light).
This mode can be toggled in quick settings."

| Mode | Shell, Start, quick settings, notifications | Title bars (compositor's and the ones GTK apps draw) | Apps' contents |
|---|---|---|---|
| `light` | light | light | light |
| `dark` | dark | dark | dark (every toolkit that follows the desktop) |
| `mixed` | dark | dark | light |

**One way in**: `kite-shell-config mode light|dark|mixed` (also reached as
`kite-shell-config set kite-shell theme_mode X`). It writes `[kite-shell]
theme_mode`, `theme_shell` (`dark` in dark and mixed) and, for a dark choice,
`theme_last_dark` in shell.ini; builds wayfire.ini (the compositor's colours,
below); and starts `kite-accent` in the background for the apps. The shell and
Settings call it; `kite-shell-action theme-mode light|dark|mixed|toggle|cycle`
is the shell's action `theme-mode` (works without the shell through
`python3 -m kiteshell.thememode`). `kiteshell/thememode.py` holds the names,
words, icons, the dark accent and the compositor colours for everyone; it has
no GTK at import.

**The apps (kite-accent)**, once per accent or mode change (the state file
says what was last applied):
- GTK 3 and GTK 4 (KiteOS apps, nm-connection-editor, pavucontrol, file
  choosers, Brave's and VS Code's GTK dialogs): the theme copy. Dark mode
  writes `KiteOS-Accent-Dark-A`/`-B` from Fluent-Light's own dark sheet
  (`gtk-dark.css`) with the dark-base accent; light and mixed write
  `KiteOS-Accent-A`/`-B`; mixed adds the dark sheet's title-bar and
  header-bar rules (each selector list cut down to the selectors inside a
  header bar) to the light sheet, so the title bars apps draw themselves are
  dark and their contents light. Every copy's `gtk-dark.css` is the dark
  sheet; every copy defines `@kite_accent_light`, `@kite_accent_dark` and
  `@kite_on_accent_dark` (B's style sheets use them). Fluent's pictures in its
  own blue (the slider's knob, the selected row's side line) are drawn with
  the accent instead; links take the accent (Fluent's #1E88E5 read at 3.7:1).
  The theme name changes with every write, so running GTK apps switch at once.
- GSettings `org.gnome.desktop.interface color-scheme` (`prefer-dark` in
  dark mode, else `default`) and `accent-color` (libadwaita's nearest of its
  nine names); `gtk-application-prefer-dark-theme` and the theme name in
  `~/.config/gtk-3.0/settings.ini`, the theme name in gtk-4.0's (not
  prefer-dark there: libadwaita warns about it).
- Through the settings portal (xdg-desktop-portal + its GTK back end, which
  reports `color-scheme`; `/usr/share/xdg-desktop-portal/kiteos-portals.conf`
  picks the back end for `XDG_CURRENT_DESKTOP=KiteOS`): libadwaita apps
  (Document Scanner), Chromium/Brave and Electron apps (VS Code) switch live.
  **Not on the ISO yet**: it adds 10 MB to download and 48 MB installed
  (xdg-desktop-portal 2.2 MB, -gtk 0.7 MB, and their hard dependencies:
  GStreamer base and good plug-ins 20 MB, iso-codes 23 MB, bubblewrap),
  measured against the ISO's package lists in a clean Debian 13 container.
  Both run only once an app asks (D-Bus activation) and then stay for the
  session. Owner to decide; without it, libadwaita apps stay light and
  Brave/Chromium take the mode only when they start (from the GTK theme).
- Qt 6 (`QT_QPA_PLATFORMTHEME=gtk3`): follows the GTK theme live, accent
  included. Qt 5 (VLC, no longer on the ISO since 2026-12-03, still in App
  Centre): Qt 5's GTK platform theme passes no colours, so kite-accent also
  sets VLC's own `qt-dark-palette` in `~/.config/vlc/vlcrc` (dark mode 1,
  else 0), which VLC reads when it starts.
- KiteOS apps and the shell: B's style sheets (`kitetheme.py`,
  `kite-palette.css`), on `theme_shell` and the theme copy.
- GTK 4 and libadwaita look (2026-12-03): `kite-shell-init` puts two
  imports at the top of `~/.config/gtk-4.0/gtk.css` (GTK 4 takes imports only
  before any rule; the user's own rules stay below):
  `/usr/share/kite/shell/gtk4-apps.css`, the GTK 4 twin of `gtk-apps.css`
  (36 px header bars, 30 px plain ones, caption buttons 46 px wide, full
  height, no gap, the last one at the window's edge with its 8 px corner,
  hover 6 %, pressed 10 %, close #c42b1c with a white glyph, the themes'
  round glyph patch removed, 8 px window corners, no line under the bar,
  AdwTabBar's chosen tab a piece of the page, KiteOS check boxes and radio
  buttons, tooltips; colours only through currentColor and the theme's
  names), and `kite-colours.css` beside it, written by kite-accent for
  libadwaita only (libadwaita's own named colours, which Fluent never uses):
  `accent_bg_color`/`accent_fg_color` (light-base accent and white, or in
  dark mode the dark-base accent and black) and in mixed mode the
  `headerbar_*` colours of the compositor's dark bar plus AdwToolbarView's
  flat top bars. Plain GTK 4 apps (pavucontrol) take their colours and mixed
  title bars from the theme copy, live. GTK 4.18 reads the user style sheet
  only when an app starts and knows no `@media (prefers-color-scheme)`, so a
  running libadwaita app keeps its accent and mixed-mode title bars until it
  is started again (its light/dark still switches live through the portal).
  Checked in the rig: `tests/rig/out/gtk4-sheet.png`.

**Icons on dark surfaces** (owner, 2026-12-02: "use the same icon pack but
apply a filter to it, so other 3rd party icons or other icon packs still
fit"; "more pop in dark mode"). GTK 3 has no icon filter in CSS
(`-gtk-icon-filter` is GTK 4 only; checked on 3.24.49), so
`/usr/lib/kite/ui/kitedarkicons.py` makes a filtered copy of whatever icon
theme is in use, `~/.cache/kite/icons/Kite-Dark-Icons` (Hidden, inherits the
theme, so every symbolic icon falls through unchanged): only coloured icons
(Applications, Places, MimeTypes, Devices, Categories, Status), each one SVG
that draws the original through an SVG filter: saturation x 1.22,
brightness x 1.10; near-white icons (average lightness over 0.78: file
pages) saturation only, no glare; dark icons (under 0.36) also a soft light
glow outside and a light rim just inside the outline. `kitetheme.Follower`
makes it in the background (`Gio.Subprocess`, a lock file, a stamp of the
themes' folders: made again only when the theme or an app's icons change)
and then uses
it as the process's icon theme where the surface is dark: the shell
(taskbar, Start, quick settings, notifications, Task view, the desktop) in
dark and mixed mode, apps in dark mode. In mixed mode an app's content keeps
the plain icons; a coloured icon in a title-bar tab that is not the chosen
one goes through `kitetheme.dark_icon()` (KiteOS apps' tab icons are
symbolic today). The process follows the account's icon theme itself
(GSettings `icon-theme`), since GTK stops doing so once a process sets its
own. Not done: third-party apps in dark mode (would mean changing the
account's icon theme, which Settings shows) and the compositor's previews
(kite-peek, switcher), which read the icon files directly.
Since 2026-12-22 KiteOS's own theme is drawn for dark surfaces as well and says
so (`X-Kite-Dark=ready` in its index.theme): its icons are not copied but show
as drawn, so the copy only holds what apps bring themselves (92 icons and
0.9 MB in the rig, were 3.9 MB). Another icon pack still goes through the filter.

**The accent on a dark base** (`thememode.dark_accent`, as Windows' dark-mode
accent, its "light 2" shade): the light-base accent (desktop.json's own or the
wallpaper's) in HSV keeps its hue; saturation x 0.65; value at least 0.70;
then the value rises in 0.01 steps to 1.0, and after that the saturation
falls, until the colour reads at 5.5:1 on the darkest card (#2C2C2C; 6.3:1 on
#202020). Text and symbols on it are black (8:1 or more). A colour that
already reads at 4.5:1 on #2C2C2C is kept, so applying it twice changes
nothing. Windows' blue #0078D4 becomes #53ABEE (Windows: #60CDFF); orange
#CA5010 becomes #E98D5D; the KiteOS default from bloom.jpg #2760F2 becomes
#7CA1FF. It is used in the dark copy, for the compositor in dark and mixed
mode (`look.ini` is made again from what the shell sent), and as
`@kite_accent_dark` for the shell in mixed mode.

**The compositor's colours** (written by `kite-shell-config build` from
`theme_mode`, after the base file and before the user's own choices; agent C's
plug-ins read them live; `\#RRGGBBAA`):

| Section | Key | Light | Dark and mixed |
|---|---|---|---|
| `kite-decor` | `active_color` / `inactive_color` | `thememode.page(accent)`, both (2026-12-17) | #202020, both |
| | `text_color` / `inactive_text_color` | #1B1B1B / #6E6E6E | #FFFFFF / #9A9A9A |
| | `border_color` | #000000 at 10 % | #FFFFFF at 8 % |
| `kite-switcher` | `card_color`, `text_color` | #F3F3F3, #1B1B1B | #2C2C2C, #FFFFFF |
| `kite-peek` | `card_color`, `text_color` | #ECECEC, #1B1B1B | #2C2C2C, #FFFFFF |
| `kite-overview` | `backdrop_color` | `thememode.backdrop(accent)`: the window colour, a step darker | #181818 |
| | `pill_color`, `text_color` | #FFFFFF, #1B1B1B | #2C2C2C, #FFFFFF |

**Where it is chosen**: Settings > Appearance, first row "Choose your mode"
(Light / Dark / Mixed, with a line saying what the choice does; it follows a
change made elsewhere while the page is shown, one file monitor). Quick
settings: the tile "Light mode" / "Dark mode" / "Mixed mode" (sun, moon, half
circle, KiteOS icons `kite-theme-light|dark|mixed-symbolic`); a click goes
between light and the last dark choice (Windows' one-click habit), its ›
opens "Colour mode" with the three, the one in use marked. First login and
Reset the desktop: light. The lock and login screens are not changed by it.

**Battery**: nothing runs while idle. A switch is one `kite-shell-config`
run (35 ms in the rig) and one `kite-accent` run in the background (0.3 s
light, 0.4 s dark, 0.5 s mixed on the rig's desktop CPU; on the Chromebook's
N4020 a few times that, once per switch); the shell already watches shell.ini.
The portal, if added, is two processes started on first use.

**Checked in the rig** (kite2-dm-a, 2026-12-02; screenshots
`tests/rig/out/dm-a-*.png`; the portal, Chromium, VLC, PyQt5/6 and
gir1.2-adw-1 were installed in that container only):

| App or surface | Light | Dark | Mixed | Live switch |
|---|---|---|---|---|
| KiteOS apps (Settings, Files) | OK | OK | OK (Settings' bar dark; Files' tab bar stayed light: B's style sheet) | yes |
| Shell: taskbar, quick settings, tile and chooser | OK | OK | OK | yes |
| GTK 3 app (nm-connection-editor), widget sampler | OK | OK (black text on the accent, black switch knob, accent knob and line) | OK, own title bar dark | yes |
| GTK 4 app (pavucontrol) | OK | OK | OK, own title bar dark | yes |
| GTK file chooser, portal file chooser | OK | OK | OK, header bar dark | new dialogs |
| libadwaita (Document Scanner, a test window) | OK, KiteOS accent and caption buttons | OK with the portal (dark-base accent); stays light without it | light, title and tab bars dark (kite-colours.css) | light/dark yes, with the portal; accent and mixed bars at the app's next start |
| Qt 6 (test window, gtk3 platform theme) | OK | OK, dark accent | light; Qt draws its own title bar, light | yes |
| Qt 5 (test window) | OK | stays light (no palette from GTK in Qt 5) | light | no |
| VLC (Qt 5, XWayland) | OK | OK through qt-dark-palette | light | at VLC's next start |
| Chromium (stand-in for Brave; page with prefers-color-scheme) | OK | OK, page dark too | light, own title bar light | with the portal; without it only at start |
| Compositor title bars, Alt+Tab, previews, Task view labels | values written (above) | values written | values written | the rig has no kite-wayfire-plugins: C checks them |
| Firefox | not on the ISO | | | |
| VS Code, ONLYOFFICE | not in the rig: VS Code follows the portal ("window.autoDetectColorScheme") or its own theme; ONLYOFFICE has its own theme setting | | | |

Limitations: libadwaita apps take a change of accent or of mixed mode at their
next start (GTK 4 reads the user style sheet once); apps that draw their own title bars (Chromium/Brave, Qt) keep them light in
mixed mode; Qt 5 apps other than VLC stay light; the lock screen's picture
circle takes the accent of the theme in use (the dark one in dark mode).

## Task view (2026-12-22): KiteOS's own, as GNOME's overview

Owner: "please do research how gnome task viewer look and behave, please implement the same to our task viewer". What
GNOME does, what KiteOS takes from it and where it differs: `docs/notes/gnome-task-view.md`. Everything about Task view
further down in this file (scale, its labels, the desktop strip at the foot, the backdrop, the drop zones) is history.

- **The compositor's half**, plug-in `kite-overview` (compositor/kite-wayfire/README.md): the picture itself, the pointer,
  a finger, the touchpad, dragging, the number of desktops.
- **The shell's half** (`kiteshell/taskview.py`): the search field, the keyboard, a desktop's name, bringing a hidden
  taskbar up, taking the desktop's icons off the wallpaper while it is open.
- **Contract:** the top of `kite-overview.cpp` lists the calls and events; `tests/shell/test_taskview_keyboard.py` checks
  that the plug-in answers every one the shell makes. The field's namespace `kite-taskview-search` and its place (12 px from the top, 36 px
  high) are known to both.
- **Desktops** (`kiteshell/desktops.py`): as many as the user wants, up to nine. `desktop.json` has one entry for each, its name or
  null, and is how they come back after signing out; `[core] vwidth` counts only without the plug-in.

## One look for every toolkit (2026-12-17)

What each kind of app follows, and where it is set:

| Toolkit | Controls | Colours, light and dark | Title bar |
|---|---|---|---|
| KiteOS's apps | kite-ui.css | theme copy, kite-palette.css | their own |
| GTK 3 | gtk-plain.css, in the theme copy | theme copy, live | GTK's, gtk-apps.css |
| GTK 4 | gtk4-plain.css, in the theme copy | theme copy, live | GTK's, gtk4-apps.css |
| libadwaita | corners only, gtk4-apps.css | portal; accent at next start | GTK's, gtk4-apps.css |
| Qt 5, Qt 6 | kite-qt-style | qt-colours.conf, live | kite-decor |
| Electron, Chromium | the app's own | portal | the app's own, or GTK's |

A measure that changes in kite-ui.css changes in four places: kite-ui.css, gtk-plain.css, gtk4-plain.css and kitestyle.cpp.

## The test rig

`tests/rig/` is a Debian 13 container with a headless Wayfire, shown in a
browser: `tests/rig/rig.sh build`, `up NAME PORT`, then inside: `rig-sync`
(copy the package trees to /), `rig-session kite` (start the desktop),
`rig-env CMD` (run a command in the session), `rig-shot NAME` (screenshot to
`tests/rig/out/NAME.png`). Input: `rig-env wtype ...` (keys) and
`rig-env wlrctl pointer ...` (mouse). It draws with software OpenGL: it proves
behaviour and looks, never speed or battery use.

### The VMware test bed (2026-12-03)

For what the rig cannot show (the whole ISO: boot, live session, installer,
real services), a test-only ISO flavour and a separate VMware VM on the Windows
laptop, driven over SSH: `tests\vmware\kitevmw.ps1 build` (the
`kiteos-<ver>-vmtest-amd64.iso`, built in Docker), `create`, `start`, then
`run 'CMD'`, `shot`, `click X Y`, `key super`, `type`, `put`/`get`. Try a fix
there first (`deploy` copies changed files into the running VM, `deploy-deb PKG`
installs a freshly built package, `restart-shell`; no ISO build), then put it in
the code. Never release the vmtest ISO (root over
SSH by key). Details: [TESTING-VMWARE.md](TESTING-VMWARE.md).

### Who owns which files (parallel work, 2026-12-01)

| Area | Files |
|---|---|
| Session and compositor (main session) | `kite-session`, `kite-autostart`, `kite-shell-init`, `kite-shell-config`, `kite-wf`, `wayfire*.ini`, `autostart-skip`, `DEBIAN/*`, `tests/rig/*`, this file |
| Shell A: panel | `kite-shell`, `kiteshell/{__init__,app,panel,taskbar,tray,clock,quick,wallpaper,popup}.py`, `shell.css`, `/usr/bin/kite-shell-action` |
| Shell B: notifications, OSD, Start | `kiteshell/{notify,osd,media,start}.py`, `notify.css`, `start.css`, `/usr/bin/kite-start`, `kite-screenshot` |
| Lock and login | `kite-lock`, `/usr/bin/kite-lock`, `kite-greeter`, `kite-idle`, `/usr/sbin/kite-session-switch`, `greetd.toml`, `lock.css`, `/etc/pam.d/kite-lock` |
| Settings | `kite-settings`, `/usr/bin/kite-settings`, `kitesettings/**`, `settings.css`, `xdg/applications/kite-settings.desktop` |

Shell modules share one `Gtk.Application`: each has `start(app)` (called once
from `kite-shell` after the application has started; a missing or broken module
is logged and skipped, the rest of the shell still runs) and can be run alone
with `python3 -m kiteshell.NAME` from `/usr/lib/kite/shell`.

`kiteshell/media.py` is the one place that reads and sets volume and
brightness: `media.volume()` and `media.brightness()` return GObjects with the
properties `available`, `percent` (0-100), `muted` (volume; `mic_muted` too),
the methods `set_percent(n)`, `step(delta)`, `toggle_mute()`,
`toggle_mic_mute()`, and a `changed` signal. They listen for outside changes
by events (`pactl subscribe`, a Gio monitor on the backlight file), only
while something is connected to `changed`.

`~/.config/kite/desktop.json` holds what the shell draws: `{"wallpaper":
"/path.jpg"}` for now. Settings writes it (whole file, renamed into place);
the shell watches it with a Gio file monitor and runs
`/usr/lib/kite/desktop/kite-accent` after a wallpaper change.

## Direction, second round (owner, 2026-12-01 evening)

"make kite-start, alt tab, and task viewer integrated with our DE, also adjust
other kite apps so it match our new DE. I want to remove xfce completely, also
develop basic goodies for this DE. also complete set of icon packs, please
learn from other design we have done."

So this is no longer a second session beside XFCE. It is **the** KiteOS
desktop:

- **kite-shell becomes the whole desktop package and replaces kite-desktop**
  (`Conflicts`/`Replaces`/`Provides: kite-desktop` when the move is made). It
  may ship paths kite-desktop has today (`/usr/bin/kite-start`,
  `/usr/bin/kite-tasks`, ...). What is still wanted from kite-desktop
  (wallpapers, avatars, the Brave wrapper, kite-accent, Task Manager) moves
  into kite-shell; everything XFCE or X11 goes, with the XFCE packages in the
  ISO lists (work package H, done last).
- **Start is part of the shell process** (`kiteshell/start.py`, action
  `start` of org.kiteos.Shell; `/usr/bin/kite-start` just calls it). Since
  25 December 2026 it has the look of the owner's pictures (`docs/audit/start.md`:
  his words, each part, what was decided): a search field with ">" for commands,
  pinned cards, the four apps used last, All Apps by the alphabet in two columns
  with an index, folders that unfold in place, a search with the best match and its
  actions, processor and memory in the foot. The window, keys and drag and drop are
  in `start.py`; the parts in `startapps.py`, `startresults.py`, `startfoot.py` on
  `startkit.py`; what needs no screen in `startdata.py`, `startcommands.py`
  (programs, history, ending an app, `start-commands.json`) and `startpages.py`
  (Settings' pages, read from their files). `start.json` gained `pinned`, `foot`
  and `commands`. **Alt+Tab
  and Task view are the compositor's** (`switcher` and `scale`, with live
  pictures of the windows, which no client can get in this Wayfire), opened
  from the keyboard, the taskbar's Task view button and three-finger swipes.
- **Our own basic apps** in place of XFCE's: Files (Thunar), Terminal
  (xfce4-terminal), Text Editor (Mousepad), Image Viewer (Ristretto),
  Screenshot (xfce4-screenshooter), Calculator, plus removable-drive
  notices in the shell (thunar-volman). Task Manager and App Centre exist and
  get the new look.
- **A KiteOS icon theme** of our own in the family style of the owner's
  Android apps, complete for what KiteOS shows, inheriting Adwaita and hicolor only
  (Papirus removed 2026-12-02); third-party apps keep their own icons
  (changed 2026-12-15: the well-known ones are drawn in the KiteOS style too, see HANDOFF).

### Design language (learnt from the owner's other designs)

Sources: the Android app family (Files, Gallery, Weather, Music, Video: design
notes in `Code\Personal\files-android\docs\design\README.md`, icon generator
`docs/design/icon-2026-11/icons.py` on that repository's `origin/main`), KiteOS
Start's canvas, and the current KiteOS desktop.

- **Layout stays the KiteOS one**: a Windows-11-like taskbar and Start (Start
  and the apps centred on the bar, quick settings beside the clock,
  notifications above the calendar). The family look goes inside it.
- **The reference: Windows 11, with enhancements** (owner, 2026-12-01: "our
  ui reference is windows 11 with enhancement"). When in doubt about layout,
  spacing, motion, wording or behaviour, do what Windows 11 does (Fluent:
  Mica-like calm surfaces, rounded corners, no lines where spacing can
  separate, Segoe-like type ramp in Inter, Fluent colour icons), then improve
  on it where it clearly helps, and say so.
- **Windows is the reference, not the ceiling** (owner, 2026-12-01: "I know I
  say anything like windows, but if you have any initiative to make better ui
  please go ahead"). Where something can clearly be better than Windows
  (clearer, calmer, fewer clicks, better use of a 1366 x 768 screen), do it,
  keep it inside this design language, and say in the report what you chose
  and why, so the owner can veto it.
- **1366 x 768 first** (owner): most laptops have it. Title bars are low
  (36 px), everything fits above the 40 px bar, nothing needs a bigger screen.
- **Colour**: the accent comes from the wallpaper (kite-accent) and is read
  from the theme (`@theme_selected_bg_color`); surfaces are the theme's
  greys with its 5 % accent tint. Never a fixed blue. Light only for now, but
  no colour is written in a way that would stop a dark variant (use theme
  colours, `alpha()`, `shade()`, `mix()`).
- **Shapes: subtle rounded rectangles, not pills** (owner, 2026-12-01
  evening: "make it squircle on all screen, no rounded pills like android",
  then, with Windows 11's taskbar as the example, "the squircle should not
  too much like this"; this replaces the earlier "every button a pill or a
  circle"). Use Windows 11's own radii: **4 px for every control** (buttons,
  taskbar and tray buttons, hover and selection highlights, text fields,
  segmented controls, chips, menu items, quick-settings tiles), **8 px for
  everything that floats or frames** (cards, menus, tooltips, the volume
  pop-up, notification cards, Start, quick settings, the calendar panel,
  dialogs, windows). Caption buttons (minimise, maximise, close) are 46 px
  wide, the bar's full height, with a square hover fill; close turns red
  (#c42b1c) with a white glyph. Thin bars (sliders, progress bars, scroll
  bars) keep only a 1 to 2 px softened corner. On the taskbar the fill is a
  light see-through tint of the text colour (6 % on hover, 9 % when open or
  active, no border), the buttons are 40 x 36 in the 40 px bar, and the
  running mark is a short rounded line under the icon (3 px high; 16 px and
  grey for an open app, 20 px and the accent for the active one). Circles
  only for things that are round in Windows 11 too (a person's picture,
  radio buttons). **One exception: toggle switches stay pill-shaped**, a
  rounded track with a round thumb, as in Windows 11 (owner: "for the switch
  keep it pills"). A group of tabs or buttons still sits in the true centre
  of its bar; a lone button still hangs on the edge.
- **Refinement: radius by size, pills where they fit** (owner, later the
  same evening: "use pill shape where it fits and squircle size should be as
  it fit as well"). The radius follows the element's size, so a small thing
  and a large thing look equally rounded: about **one eighth of the height**
  (a 24 px chip 3 px, a 32 px button 4 px, a 48 px tile 6 px, a 64 px card
  header 8 px, a 320 px panel 8 to 12 px), never under 3 px, panels and
  windows 8 px, large surfaces (Start, quick settings, lock card) up to 12 px.
  **Pills where they fit**, as Windows 11 uses them: toggle switches; small
  labels, badges, counters and status tags ("Connected", "3 new"); the
  Task view window labels; search fields that stand alone in a bar (the
  taskbar search if it ever exists, Start's search); slider tracks and
  thumbs (round); progress bars. Everything that is clicked as a button, a
  tile, a list row or a text field in a form stays a rounded rectangle.

  The steps (named in `kite-ui.css`'s header; height ÷ 8, rounded to the
  nearest step): **xs 3 px** (up to 27 px), **s 4 px** (28 to 35 px), **m 5
  px** (36 to 43 px), **l 6 px** (44 to 59 px), **panel 8 px** (cards, menus,
  pop-ups, dialogs, windows), **surface 12 px** (Start, quick settings, the
  lock card), **pill 999 px**. A filled thing inside a padded one stays
  concentric: outer = inner + padding. Decisions, element by element:

  | Element | Height | Corners |
  |---|---|---|
  | Button (`kite-pill`, `kite-round`), text field, drop-down list | 36 px | 5 px |
  | Compact button, drop-down (Settings), dialog button, menu item | 28 to 34 px | 4 px |
  | Header-bar button and field | 28 px | 4 px |
  | Segmented control: track / chosen part | 36 / 30 px | 7 / 4 px (header: 28 / 24 px, 5 / 3 px) |
  | Side-bar row (Settings, Task Manager, App Centre, Files) | 36 to 38 px | 5 px |
  | Small icon button (notification close, tab close) | 20 to 24 px | 3 px |
  | Terminal tab, notification action | 28 to 30 px | 4 px |
  | Image Viewer dock button | 38 px | 5 px |
  | Task Manager performance tile (two lines) | about 48 px | 6 px |
  | Calculator key | 52 px | 6 px |
  | Banner, wallpaper and login-background thumbnail | 40 to 86 px | 6 px |
  | Picture tile round a thumbnail (thumbnail 6 + 4 px padding) | about 95 px | 10 px |
  | Start: a pinned card, a row, a search result | 33 to 97 px | 6 px |
  | Start: search field, an open folder | 36 px, any | 8 px |
  | Card, list frame, menu, pop-over, dialog, notification card, window top, Image Viewer dock | any | 8 px |
  | Tooltip | 26 to 40 px | 5 px |
  | Task Manager graph (drawn) | any | height ÷ 8, 3 to 8 px |
  | Start drawer, lock card (quick settings: the panel agent) | large | 12 px |
  | Key cap in a shortcut list (it is read as a key, not a tag) | 22 px | 3 px |
  | Lock screen: password box, arrow, corner buttons | 40 px | 5 px |
  | Toggle switch, slider track, progress bar, scroll-bar thumb | any | pill |
  | Slider thumb: a 20 px white disc, accent dot that grows on hover/press | 20 px | round |
  | Check box (accent, bold white tick) / radio button (grey disc; accent, white dot) | 20 px | 4 px / round |
  | Status tag, small label (`kite-chip`, `kite-tag`: "Needed", zoom "100 %", App Centre badges, Drivers states, lock battery) | 24 to 40 px | pill |
  | Counter (`kite-badge`, accent fill) | 18 px | pill |
  | Volume and brightness pop-up | 42 px | pill (a capsule, as Windows 11's) |
  | A standalone search field (`entry.kite-search-bar`; Start's own has 8 px since 2026-12-25) | 36 px | pill |
  | Search field of a page or a find bar (Settings, Task Manager, Text Editor, App Centre) | 28 to 36 px | 4 to 5 px, a field like any other, as in Windows 11's Settings and Notepad |
- **Type**: Inter. Page titles large and bold (the family's "expressive"
  headline: 24 to 28 px), section labels small and muted, body 10 pt.
- **Tone: professional** (owner, 2026-12-01, on the first icon sheets: "we
  use in the laptop or pc that some people using for work, please make it
  more looks professional than playful"). A work computer: calm, precise,
  restrained colour; nothing cute.
- **Icons**: the family's hues stay (Files amber, Images coral, Music violet,
  Video teal, Weather blue), but not the phone look: no white circle badge and
  no candy gradients. An app icon is the object itself in two or three flat
  layers with a subtle gradient of one calm hue (folder about #F2A93B to
  #D98A1E), crisp geometry, small consistent corner radii. File types are a
  light page with one coloured element. Bars and buttons use one-colour
  symbolic icons with strokes that read as about 1.5 px at 16 px.
- **Motion**: 150 ms or less, fade with a small slide or zoom, nothing
  bounces.
- **Shared code**: apps use `/usr/lib/kite/ui/kiteui.py` and
  `/usr/share/kite/ui/kite-ui.css` (window with our header bar, pills, cards,
  rows, page titles, empty states) so that every KiteOS app looks the same.
  The shell has its own `shell.css` with the same shapes.

## The owner's UI checklist (every complaint so far, to apply everywhere)

Owner, 2026-12-01 evening: "you know what i complain so far right about the
ui, please fix that everywhere". Each line is something he pointed at on one
screen; it holds for EVERY screen, app, pop-up and dialog. Every agent checks
its own area against this list before reporting, and the audit checks all of
it.

1. **Title bars low**: 36 px header bars, 32 px compositor bars; nothing tall.
2. **No line under the title bar**, and no stray separator lines anywhere
   spacing or a background change can do the job (side-bar dividers,
   lines before caption buttons, toolbar under-lines).
3. **Caption buttons as Windows 11**: minimise, maximise, close on every
   window; 46 px wide, full bar height, square hover, close red #c42b1c.
4. **Taskbar as Windows 11**: Start and apps centred as one group; every
   button the same size with 24 px coloured icons (Start = the app grid);
   subtle hover (6 %/9 % tint, 4 px corners, no border); short running line;
   the right end tidy and evenly spaced (tray with overflow, quick-settings
   pill, clock).
5. **Quick settings as Windows 11** (reference
   `tests/rig/out/ref-win11-quick-settings.png`): tiles, labels under them,
   round slider thumbs, Wi-Fi/Bluetooth/output choosers inside the card.
6. **Notifications above the calendar** in the clock's pop-up.
7. **Motion as Windows 11**: windows open and close with a small zoom and
   fade, minimise towards the taskbar; nothing bouncy or slow.
8. **Icons**: professional, not playful, and not dull (vividness level 3);
   one consistent weight per row; complete (no fallback to another theme);
   uniform sizes side by side.
9. **Shapes**: no Android pills on buttons or fields; corners subtle and
   scaled to the element's size; pills only where they fit (switches,
   badges, tags, Task view labels, standalone search, slider tracks/thumbs).
10. **Nothing crowded**: one job per row (Files: tabs row, command row,
    action row, as Explorer); groups of related buttons together; a real
    search field where search matters, not just a magnifier.
11. **Nothing looks disabled unless it is**: a control with one choice still
    reads normally.
12. **Every window fits and its title bar is reachable**: 1366 x 768 first;
    nothing opens off screen or taller than the screen.
13. **Apps without their own title bar get ours**, light and Windows-like.
14. **Task view**: white pill labels with a soft shadow, search by typing,
    a desktop strip for several desktops.
15. **Alt+Tab simple**: one light card of window previews, nothing moving
    but the selection frame.
16. **Hover previews** above taskbar buttons, with peek.
17. **The desktop responds**: right-click menu and desktop icons.
0. **Better than Windows 11 is welcome** (owner: "you more than welcome to
   redefine the better ui than windows 11"). Windows 11 is the floor, not
   the goal: where a screen can be clearer, calmer or quicker than Windows,
   do it, and list it in the report as an improvement for the owner to see.
18. **All apps look alike**: same header bar, cards, rows, buttons, spacing,
    type and icons; Windows 11 is the reference, improved where it clearly
    helps; selection without extra marker bars; a clear keyboard focus ring.

## The audit at the end (owner, 2026-12-01)

"at the end I want you run Audit on the entire ui/ux things". When every part
is in and XFCE is out, the whole desktop is audited at 1366 x 768 by reviewers
who did not build it, each walking the real thing in the rig:

- **Consistency**: one look across the shell, Start, lock and login, Settings
  and every app (shapes, spacing, type sizes, icon sizes and style, colours
  from the theme, wording and capital letters, British English).
- **Fit**: nothing clipped, overlapping or off-screen at 1366 x 768; pop-ups
  and dialogs inside the screen; sensible default window sizes.
- **Flow**: every common task end to end (open an app, switch, snap,
  minimise, lock and unlock, connect Wi-Fi, change wallpaper, copy files,
  take a screenshot, change volume, read and clear notifications), counting
  clicks and dead ends.
- **Keyboard and focus**: every shortcut in wayfire.ini, Tab order, Escape
  closes what it should, focus is visible, nothing traps the keyboard.
- **States**: empty, loading, error, offline, no battery, no Bluetooth, long
  names, many items.
- **Accessibility basics**: contrast of text and icons against their
  backgrounds, target sizes, text scaling at 1.25.
- **Motion**: under 150 to 220 ms, no flicker, no jump, nothing animating
  while idle.

Findings are ranked, fixed, and the fixed screens looked at again; what is
left open is listed for the owner with screenshots.

**And an end-to-end test before it** (owner, 2026-12-01 evening: "on end to
end test later make sure everything work, audit ui/ux make sure everything
fluid and unidesign"). From the installed packages, not the source tree:
start the session as a new user, then work through every app and every
Settings page, the bar, Start, Task view, Alt+Tab, notifications, lock and
unlock, the login screen, files copied, a screenshot taken, the wallpaper
and accent changed, apps opened from Files, and log out. Every step must
work; any failure is a finding. The audit then judges two things above all:
**fluid** (no stutter, flicker, jump, slow open or blank frame; animations
smooth and consistent; nothing waits on the main loop) and **one design**
(every surface looks like it came from the same hand: shapes, spacing, type,
icons, colours, motion, wording).

## Decided 2026-12-02 (owner)

After the audit (`docs/AUDIT-desktop2.md`, section 3):

- **Kept as built**: the extra auto-hide mode `overlap` (the taskbar hides
  only while a window covers its place) beside Windows' on/off; the
  wallpaper slideshow keeps one accent colour (desktop.json's picture's),
  not a new one per picture; the rows that appear on both Appearance and
  Accessibility (text size, pointer size, reduce motion); desktop pictures
  in Task view's layout. Later the same day, also kept: Terminal's tab keys
  Ctrl+Shift+T / Ctrl+Shift+W (Ctrl+T and Ctrl+W belong to the shell),
  Terminal tabs named after the folder, Text Editor's command row under its
  tabs, and sticky keys loaded by default with Shift ×5 asking first.
- **OpenVPN** on the ISO: `network-manager-openvpn` and
  `network-manager-openvpn-gnome` (its auth dialog, which
  `kiteshell/secrets.py` runs with `--external-ui-mode`; also the OpenVPN
  page of the connection editor). 958 KB + 151 KB to download, 4.3 MB
  installed; nothing GNOME Shell or Evolution.
- **Bluetooth file transfer** on the ISO: `bluez-obexd` (Settings >
  Bluetooth > Files appears when it is there). 4.7 MB to download, 21 MB
  installed (Evolution's address-book libraries, libsoup 3, libphonenumber;
  about 10 MB of it translations and docs); started by D-Bus only when used.
- **The white pointer**: `dmz-cursor-theme`, DMZ-White the default for new
  accounts (`kite-shell-init`, GSettings and `kite-shell-config set input
  cursor_theme`), the login and lock screens
  (`60_kite-cursor.gschema.override`), Wayfire (`wayfire.ini` [input]) and
  X11 apps (the `x-cursor-theme` alternative, ISO hook
  `0610-kite-cursor.hook.chroot`; Wayfire also passes XCURSOR_THEME on).
  Adwaita where DMZ-White is not installed. 192 KB to download, 3.5 MB
  installed.
- **The calendar's weeks** start on Sunday when `kite-shell date_order` is
  `mdy`, else on the first day of the region whose formats are in use
  (LC_TIME; Monday without one); `week_start` (Settings > Region) says
  another (`kiteshell/clock.py` `first_weekday`); an open
  calendar follows a change at once.
- **Tabs** in the title bar for Files, Terminal and Text Editor (A4-17,
  A5-14).

## The shared app host (kite-apphost, 2026-12-02)

Approved by the owner after `docs/FOOTPRINT-v1-v2.md`: each KiteOS app was
its own Python + GTK process (35–40 MiB PSS each) and took 0.35–0.58 s to
show a window. Now most of them share one process, and the measurements
before and after are in that file ("After the shared app host").

- **One host, D-Bus activated**: `/usr/lib/kite/apps/kite-apphost` owns
  `org.kiteos.Apps` (`/org/kiteos/Apps`, method `Launch(s app, as argv,
  s cwd, a{ss} env) → (i status, s message)`, and `Status`), started by
  D-Bus (`/usr/share/dbus-1/services/org.kiteos.Apps.service`) on the
  first launch, not at sign-in. It imports GTK and `kiteui` once; an app's
  own code on that app's first launch (`kiteapps/apphost.py` `APPS`).
- **Each app stays itself**: its own `Gtk.Application` (id, single
  instance, actions, keyboard shortcuts, `window-added`), registered on the
  bus under its own name, so `gdbus call ... org.kiteos.Settings ...
  org.gtk.Actions.Activate open-page` and a second start of the app on its
  own still reach it. Its own Wayland app id: GTK sends the program name as
  the app id when a window is mapped, so the host sets the program name of
  the window's app in an emission hook on `realize` (before the first map;
  a hook on `map` runs after GTK has already sent the id; about 165 calls and well under 1 ms per Files window). The
  taskbar, pins, Alt+Tab and the .desktop files see `kite-files`,
  `kite-text` ... as before. Apps derive from `kiteui.Application`, which
  leaves out GTK 3's profiler export (a fixed object path that lets only one
  `Gtk.Application` register per process).
- **Launchers are clients**: `/usr/bin/kite-files` ... `exec
  /usr/lib/kite/apps/kite-app APP STANDALONE "$@"`, a bash script that hands
  the arguments (unchanged, quoted for GVariant), the current folder and
  `XDG_ACTIVATION_TOKEN` / `DESKTOP_STARTUP_ID` over with one `gdbus call`
  (no Python, no GTK: 5–7 ms in the rig) and prints what the app says
  (`kite-settings nopage`, `kite-files --properties /missing`) with its exit
  status. It runs the app on its own (`exec STANDALONE`) as root (pkexec,
  sudo: never the person's host), with `KITE_APPHOST=0`, without a session
  bus or gdbus, for `--help`/`--list`, and when the host cannot start or
  answers 75 (the app is already running on its own, or the host failed to
  load it). The host answers once the app has handled the command line, or
  after 1 s at the latest when the app is in a modal dialog (a nested main
  loop), so a client never waits for a dialog. The standalone programs are
  unchanged and still work alone.
- **Which apps**: Files, Text Editor, Calculator, Screenshot, Edit
  launcher, Settings, Paint, Font Viewer, Clock and Sound Recorder (2026-12-20; Clock's alarms ring
  through systemd user timers that run `kite-clock --ring` on its own, never in
  the host). Those alarm units (`kite-clock-alarm-*.timer` and `.service`) live in
  `~/.config/systemd/user`, written by Clock, and stay there if kite-shell is
  removed (each would then fail to start, harmlessly; delete them by hand). **Not** Preview (it replaced Images on 2026-12-03 and runs as its
  own process: Poppler reads PDFs, and a damaged file that crashes it must not
  take the host's other windows with it; see `docs/PREVIEW.md`), Terminal (VTE and the shells in it: a crash of the host
  would end every running shell, and its shells would get the host's
  environment), Task Manager (it must stay usable when the host hangs, and
  restarts itself as administrator), App Centre (long installs through
  pkexec; another package). Settings is in by measurement (see the footprint
  file): in the host it adds 7.3 MiB against 39.2 MiB as its own process,
  and opens in 65–150 ms instead of 300 ms when the host is warm; the polkit agent names the app of the focused
  window when a request comes from the host (`polkitagent.focused_app`), so
  its prompts still say "Settings wants to …".
- **Lifetime and battery**: it stays while any of its windows is open, and
  exits 10 minutes after the last one closed (2 minutes when
  `/run/kite/power` says `saving`, read when the last window closes;
  `KITE_APPHOST_IDLE=SECONDS` in the activation environment overrides it).
  One `timeout_add_seconds` exists only while it idles; nothing polls; with
  no window open it runs `gc.collect()` and `malloc_trim(0)` once. Started
  but never asked, it leaves after the same time. When the idle time runs
  out it gives up its bus name first, so a launch from then on starts a new
  host. SIGTERM: Files stops its copies cleanly (as on its own), then every
  window closes and the host ends.
- **Crash isolation, the trade-off**: a Python exception in one app is
  caught by PyGObject (printed, the others go on), as before. A hard crash
  (a segfault in GTK or a library) or a hang in one hosted app takes the
  others' windows with it: unsaved text in Text Editor is lost when Files
  crashes the host. The next launch starts a fresh host (D-Bus activation);
  windows are not brought back. `faulthandler` writes the stack of a crash
  to the session log, `kill -USR2 PID` the stacks of a hang. Terminal and
  Task Manager are kept out for exactly this reason.
- **What changed for the person**: `kite-text FILE` in a terminal returns
  at once (the window is open) instead of waiting until the window is closed
  when no Text Editor was open; use `KITE_APPHOST=0 kite-text FILE` for the
  old waiting. Task Manager shows the host as one row, "KiteOS apps (Files,
  Text Editor, Settings …)": ending it closes all of them. Child processes
  an app starts (Open with, Open in Terminal) get the D-Bus activation
  environment (kite-autostart's session variables, LANG) and start in the
  home folder, not the launcher's environment and folder. GTK's
  `SAME_APP` drag targets mean the same process: tab drags check the app
  (`kiteui.same_app`), so a Text Editor tab cannot be dropped on Files'
  tabs. Tabs move between windows of the same app: dropped on another
  window's strip they join it (a window's last tab closes that window),
  dropped anywhere else they open in a new window (Files, Text Editor with
  its unsaved text and undo, Terminal with the running program). Each CSS file is put on the screen once (`kiteui.init`); `files.css`
  is now also loaded beside Text Editor's windows (its rules are classed
  `kite-files-*`, except the rubber band's accent colour).

## Rules for an agent working on a package

- Edit only the files your package owns, plus `tests/shell/test_<area>_*.py`.
  Never edit `wayfire*.ini`, `kite-session`, `kite-autostart`, `DEBIAN/*`,
  `tests/rig/*`, this file, `kiteui.py`, `kite-ui.css`, or another package's
  files; read anything. Say in your report what you need changed elsewhere
  (compositor settings can be tried with `kite-shell-config set`).
- No git commit, stash, reset, branch switch or push: the main session
  commits, and may do so at any moment, so write files early and keep the
  tree runnable. Never touch `Code\Personal\kite-os` (the `main` checkout) or
  the Docker containers `kite-rig`, `kite-graphics` and `kite2-rig`.
- Install nothing on the Windows host; it has no Python. Everything runs in
  your own rig container: `bash tests/rig/rig.sh up NAME PORT` from the
  worktree root, then `bash tests/rig/rig.sh sh NAME 'rig-sync && rig-session kite'`
  after each round of edits. `rig-env CMD` runs CMD in the session as user
  `kite` (password `kite`, sudo without one); `rig-shot PREFIX-name` writes
  `tests/rig/out/PREFIX-name.png` (look at it with the Read tool);
  `rig-log [PATTERN]` reads the session log (never print the raw log). Keys:
  `rig-env wtype -k Escape`, `rig-env wtype -M logo -k space`, text
  `rig-env wtype hello`. Mouse: `rig-env wlrctl pointer move DX DY` (relative;
  `move -3000 -3000` goes to the top-left corner) and
  `rig-env wlrctl pointer click left|right|middle`. Test apps:
  `rig-env sh -c 'mousepad >/dev/null 2>&1 &'`. pytest:
  `cd /src && PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider tests/shell -q -k AREA`.
  A Debian package you need beyond the image: `apt-get install` it in your
  container and name it in the report.
- Other packages may be missing or half-written while you work: yours must
  run without them. Do not fix theirs.
- Unix line endings, a `#!` first line on scripts, British English.
- Look at your own screenshots critically (alignment, clipping, contrast,
  1366x768 and once 1920x1080 with `rig-session kite 1920x1080`). Test, fix,
  test again: "should work" is not done.
- Finish: `bash tests/rig/rig.sh down NAME`, no processes left, and a report
  under 350 words: what you SAW working (screenshot names), what is not done
  or not verified, what runs while idle, extra Debian packages, changes
  needed in files you do not own.

## Work packages (what each part must do)

Second-round packages: **E. Icon theme** (`artwork/icons/`: a generator and
its output, the `KiteOS` icon theme under `packages/kite-shell/usr/share/icons/KiteOS`).
**F1. Files** (`/usr/lib/kite/apps/kite-files` + `kitefiles/`). **F2. Terminal,
Text Editor, Image Viewer, Calculator, Screenshot** (`/usr/lib/kite/apps/kite-terminal`,
`kite-text`, `kite-images`, `kite-calc`, `kite-screenshot-app`, each with a
launcher in `/usr/share/applications`). **G. The existing KiteOS apps** in the
new look and working on Wayland (`kite-tasks`, App Centre, `kite-drivers
--window`, the installer's launcher). **H. XFCE out** (main session): the
package move, ISO lists, live hooks, Calamares' display manager, tests.
Package B changes: Start is `kiteshell/start.py` inside the shell, not a
process of its own.

Each is independent and meant for its own agent with its own rig container
(`rig.sh up kite2-a 6082`, `kite2-b 6083`, `kite2-c 6084`, `kite2-d 6085`;
screenshots prefixed `a-` ... `d-`). An agent edits only its files (ownership
table), commits nothing, runs everything inside its container (the Windows
host has no Python), and reports what it SAW working.

**A. Shell process and panel.** `kite-shell`: `Gtk.Application`
`org.kiteos.Shell`, loads `shell.css` (+ `notify.css`), calls `start(app)` of
`wallpaper`, `panel`, `notify`, `osd`, `gestures`, each in try/except;
actions `quick-settings`, `calendar`, `close-popups`; `/usr/bin/kite-shell-action NAME`
(gdbus wrapper). `wallpaper.py`: BACKGROUND layer per monitor from
desktop.json, cover-scaled, file monitor, runs kite-accent after a change.
`panel.py`: 40 px bottom bar on the first monitor: Start (`kite-start`), Task
view (`wf.call("scale/toggle")`), taskbar; right: tray, quick-settings button
(network + volume + battery icons), clock. `taskbar.py`: pinned + running
apps grouped per app through Libxfce4windowing, app id to .desktop matching
(desktop id, then StartupWMClass), accent mark, click = start / focus /
minimise, list of titles for several windows, middle click = new window,
right click = New window / Pin / Unpin / Close; pins in
`~/.config/kite/taskbar.json` (first run: kite-install, brave-browser,
onlyoffice-desktopeditors, thunar, xfce4-terminal, kite-apps, kite-settings
where installed). `tray.py`: StatusNotifierItem host with Dbusmenu menus.
`clock.py`: one wake a minute; calendar pop-up styled like the X11 desktop's.
`quick.py`: Wi-Fi tile (NM), Bluetooth tile (BlueZ, only with an adapter),
volume and brightness sliders (`kiteshell.media`), power mode tile (as the
colour-mode tile: a click switches Battery saver on and back to the last other
choice, its › opens a chooser of Battery saver / Balanced / Best performance;
one `pkexec kite-power` at a time, a choice made while one runs is kept and
run after it, so no click is lost: `PowerChoice`; it follows `/run/kite/power`
by a file monitor while the card is open), battery (UPower), Settings / Lock / power
menu. `popup.py`: shared pop-up (Escape, click outside, one at a time).

**B. Notifications, OSD, Start.** `media.py` (contract above; `pactl`,
`/sys/class/backlight` + `brightnessctl`, `KITE_BACKLIGHT_DIR` for tests).
`osd.py`: actions `volume-up/-down/-mute`, `mic-mute`, `brightness-up/-down`
(2 % steps) + a 1.5 s OVERLAY pop-up above the taskbar. `notify.py`: the
`org.freedesktop.Notifications` server (spec 1.2), pop-ups bottom right, three
at most, 5 s, critical stays, hover pauses, actions, images, replaces_id,
do-not-disturb, history of 50. `kite-start`: a copy of kite-desktop's
KiteOS Start made to work on Wayland (layer surface bottom-left above the
bar, keyboard focus, closes on Escape / outside click / focus loss, own
opening animation, same `org.kiteos.Start` id and `toggle` action, same
start.json). `kite-screenshot`: grim / slurp, clipboard, notification.

**C. Lock and login.** `kite-lock` on GtkSessionLock: surface per monitor,
softened wallpaper, clock, card with picture, password (python3-pam, service
`kite-lock`, worker thread), wrong-password message, Caps Lock hint, battery,
Sleep; `/usr/bin/kite-lock` returns once the screen is covered; nothing in
memory while unlocked. `kite-idle` (sh, execs `swayidle -w`: lock after
`LOCK_AFTER`, before sleep, on logind's lock signal; none of the three in
the live session, `boot=live`). `kite-greeter` for
greetd inside `cage -s`: same look, people list, session chooser, power
buttons, greetd's JSON IPC incl. multi-step PAM; `greetd.toml` (user
`_greetd`). `/usr/sbin/kite-session-switch wayland|x11|status` (root, never
automatic: greetd drop-in + default-display-manager; `--root DIR` for tests).

**D. Settings.** `kite-settings` (`org.kiteos.Settings`, `kite-settings
[PAGE]`), sidebar with search + content cards; a page is
`kitesettings/pages/NAME.py` with class `Page` (`id`, `title`, `icon`,
`keywords`, `build()`, `shown()`, `hidden()`, optional `available()`); a
broken page shows an error card. Pages: network (NM), bluetooth (BlueZ),
display (`wlr-randr` + `kite-shell-config set output:NAME ...`, keep/revert
dialog), sound (`pactl -f json`), appearance (wallpaper to desktop.json, text
size, cursor size), battery (port of `kite-power-settings`), keyboard
(layout, repeat, window keys, shortcut list), touchpad, datetime (timedated),
users (port of `kite-login-settings`), apps (defaults, start-up apps),
drivers (`kite-drivers`), about. Mock services with python3-dbusmock.

## Video and Music (2026-12-03): VLC leaves the ISO

`kite-video` (Video, `org.kiteos.Video`, `kite-video.desktop`) and
`kite-music` (Music, `kite-music.desktop`) take VLC's place as the players
for video and audio files (mimeapps.list). Both are Python + GTK 3 on
GStreamer and both run as **their own process, not in kite-apphost**: a
pipeline holds decoders, GL and audio, and a crash there must not close
Files or the Text Editor. VLC stays one click away in App Centre (like
GIMP, with its storage entry); kite-accent still sets its dark palette for
anyone who installs it. 1.x computers that had VLC keep it.

- **Packages**: kite-shell Depends on `gir1.2-gstreamer-1.0`,
  `gir1.2-gst-plugins-base-1.0`, `gstreamer1.0-plugins-base`, `-good`,
  `-ugly` (WMA, ASF/WMV), `gstreamer1.0-libav` (H.264, H.265, VP9, MPEG ...),
  `gstreamer1.0-gtk3`, `gstreamer1.0-gl`. The ISO adds
  `gstreamer1.0-plugins-bad` (kite-apps list): MPEG-TS/PS demuxers (.ts,
  .mts, .m2ts, .mpg, .vob), AV1 (aom) and the `va` plug-in for VA-API
  hardware decoding; it drags in about 160 MB (oneDNN and ONNX Runtime for
  plug-ins KiteOS never uses), so it is kept off Depends and can be removed
  (the player then says which part of a file it cannot read).
  `gstreamer1.0-vaapi` is not used (deprecated upstream; `va` replaces it).
  Installed size on a clean trixie with GTK: VLC + qt5-gtk-platformtheme
  230 MB; the GStreamer set 253 MB, 420 MB with plugins-bad; so about
  +190 MB against VLC (+23 MB without plugins-bad).
- **Video**: playbin; picture through gtkglsink (GPU scaling) when an
  Intel, AMD or NVIDIA driver has a render node, gtksink (cairo) otherwise
  or with `LIBGL_ALWAYS_SOFTWARE` (GL on Mesa's software renderer cost 14
  times as much in the rig), and back to cairo if GL fails;
  `KITE_VIDEO_SINK=gl|cairo`. VA decoders are ranked first when they
  register; `KITE_VIDEO_HW=0` turns them off. Software decoders get at most
  4 threads (one per core held 465 MB at 1080p on a 22-thread CPU; 234 MB
  with 4). Subtitles: files beside the video with its name (`film.srt`,
  `film.en.srt`, `.ass`, `.ssa`, `.vtt`, `.sub`; the first is loaded),
  `.idx` with `.sub`, `.sup`),
  embedded tracks, a file chosen from the menu, Off; since 27 December 2026 also
  pictures (Blu-ray PGS, DVD VobSub, DVB: docs/lessons/picture-subs.md); drawn by the app over
  the picture (white, outlined, sized by the window's height, lifted above
  the controls). Audio-track menu, seek bar, volume, full screen
  (double-click, F, F11, Esc), keys (Space, Left/Right 5 s, Ctrl 60 s,
  Up/Down volume, M, Home, Ctrl+O), drag and drop (a subtitle file dropped
  on a playing video is loaded as subtitles), resume after 30 s up to 95 %
  (`~/.config/kite/video.json`, written on pause and close, with a "Resumed
  at … · Start over" chip), MPRIS `org.mpris.MediaPlayer2.kitevideo`.
- **Screen stays on while it plays**: a Wayland idle inhibitor on the
  window (zwp_idle_inhibit_manager_v1 through libwayland-client with
  ctypes, `kiteapps/awake.py`; GTK 3 has no API) stops swayidle's dim and
  lock and Wayfire's screen-off, and a logind `idle` inhibitor plus the
  MPRIS "Playing" state keep kite-idle-sleep away. Released on pause, end,
  close. Not `sleep`: the lid and Sleep still work.
- **Battery**: while playing, one 250 ms timer for the seek bar only while
  the controls are on screen; when they hide (2.5 s of a still pointer) no
  timer runs, subtitles are cleared by one-shot timers at each line's end.
  Paused: nothing runs. Rig (software decoding, cairo, 1080p30 H.264, desktop
  CPU): 34 % of one core for kite-video; 0 % paused. The Chromebook's
  N4020 with VA-API is to be measured on the device.

## Camera (2026-12-03)

`kite-camera` (Camera, `kite-camera.desktop`): photos and videos from the
laptop's camera, Python + GTK 3 on GStreamer, its own process like Video and
Music. Full notes in [CAMERA.md](CAMERA.md).

- **Window**: live picture; Photo/Video as a group on the picture above the
  shutter; the shutter in the true centre with the timer and the camera
  switch round it; the last photo or video on the left edge (opens in Preview
  or Video), the microphone and its level on the right in Video mode;
  "Camera on" / "Recording 0:12" tag at the title bar's start, settings (camera,
  size, timer, mirror, sound) in the gear's menu. Calm pages for no camera,
  busy, refused, disconnected and failed.
- **Saved**: JPEG in `~/Pictures/Camera`, H.264 + AAC MP4 in
  `~/Videos/Camera` (VA-API when there, else x264; fragmented while
  recording, so a crash leaves a playable file).
- **Battery**: the camera runs only while the window is in sight (Wayfire's
  `view-minimized`, a frame-stall check, logind sleep); out of sight nothing
  runs. Automatic size is Full HD in Best performance and on the charger, HD
  in Balanced and Battery saver, followed live with a file monitor on
  `/run/kite/power`. Test VM (test picture, 1080p, software drawing): about
  86 % of one core in sight, 0 minimised. Real cameras on the Chromebook and
  the Yoga are not measured yet (the VM has no camera).
- **Packages**: nothing new (Video's GStreamer set). `KITE_CAMERA_TEST=videotestsrc[,2]`
  shows a test picture in place of a camera.

## Paired Bluetooth devices connect by themselves (2026-12-16)

`kiteshell/btconnect.py`. A round 3 s after sign-in (once per sign-in, not when
the shell starts again), after logind's `PrepareForSleep(false)`, and when an
adapter comes on or offers Audio Source (PipeWire is ready).

- **Called:** paired + trusted, A2DP sink / hands-free / headset or classic HID,
  the one used last first, one at a time; no other sound device once one is
  connected. Not called: phones and computers (icon, or Hands-Free gateway), LE
  mice and keyboards (the adapter already waits for them).
- Those that do not answer get one more call 15 s later; then nothing runs.
- `~/.local/state/kite/bluetooth-used.json` ({address: time}) keeps when each
  was used; before it exists, WirePlumber's `default-nodes` gives the order.

## Clipboard history, emoji and the screen reader (2026-12-19)

As Windows 11's Super+V, Super+. (or Super+;) and Ctrl+Super+Enter; all three
are shell actions (`kite-shell-action clipboard|emoji|screen-reader`, bound in
wayfire.ini's `[command]`).

- **Clipboard history** (`kiteshell/cliphist.py`, `kite-clipboard-hook`): off
  by default; while `clipboard_history` is on, one `wl-paste --watch` runs the
  hook for every copy (wlroots data-control). Text (text/plain offered, up to
  1 MB) and PNG pictures (no text, up to 5 MB) are files named by their
  SHA-256, newest 25 by time; `CLIPBOARD_STATE=sensitive` (a password
  manager) is never kept. A pick: `wl-copy --type MIME < item`, the card
  closes, and when wl-copy's first process has ended (the clipboard is set)
  and a round trip on GTK's connection shows the pop-up gone, the shell's own
  virtual keyboard (`kiteshell/vkbd.py`, never the input method) sends Ctrl+V,
  or Ctrl+Shift+V when the focused app id is a terminal (`insert.TERMINALS`).
- **Emoji** (`kiteshell/emoji.py`): GTK 3's own data
  (`/org/gtk/libgtk/emoji/en.data`, `a(ausasu)`, read in a thread at the first
  opening), drawn by hand in one DrawingArea (only the rows on screen), Noto
  Color Emoji. Recent (24) in `~/.local/state/kite/emoji-recent`, the skin
  tone in `emoji-tone`. The pick is typed, never pasted, so the clipboard
  stays: while kite-osk runs it holds the input method and is asked to commit
  it (`$XDG_RUNTIME_DIR/kite/osk-type`, "TIME\nTEXT", ignored after 2 s);
  otherwise the shell's virtual keyboard types each code point on a key of
  its own (as wtype).
- **Screen reader** (`kiteshell/screenreader.py`): Orca, not on the ISO
  (about 80 MB with speech-dispatcher and espeak-ng); Settings >
  Accessibility installs it with `pkexec kite-storage install orca
  speech-dispatcher-espeak-ng`. The switch is GSettings
  `org.gnome.desktop.a11y.applications screen-reader-enabled`; the shell
  follows it (starts `orca --replace`, ends it) and starts Orca at sign-in
  while it is on. Orca's own autostart entry is skipped (autostart-skip).

## Automatic brightness (2026-12-04)

`kiteshell/autobright.py`. On by default only on a computer with an ambient
light sensor (an iio device with an `in_illuminance*` file or a name like
`als`, `acpi-als`, `light`, read from sysfs). Without one (the Chromebook, a
VM) nothing starts. The choice is `auto_brightness` in `[kite-shell]` of
`shell.ini` (missing = on), written by the **Auto brightness** quick settings
tile and the **Settings > Display > Brightness** switch (both shown only with
a sensor).

- **Sensor**: iio-sensor-proxy `ClaimLight` / `ReleaseLight`, `LightLevel` in
  `PropertiesChanged`; unit `lux` or `vendor` (the Fujitsu's coarse 0, 8, 16).
  Claimed only while Auto is on, the computer awake (logind `PrepareForSleep`),
  the screen unlocked (the `org.kiteos.Lock` session-bus name is the lock
  screen) and not idle-dimmed (`$XDG_RUNTIME_DIR/kite-idle-dim`, written by
  `kite-idle-sleep dim`, watched with inotify). The idle dim and the undim
  therefore work on top of Auto and nothing fights them.
- **Curve**: anchors on a log scale of light (`log2(1 + level)`). Lux defaults
  0 lx 15 %, 10 lx 30 %, 50 lx 45 %, 200 lx 60 %, 1000 lx 80 %, 5000 lx 100 %;
  vendor 0 20 %, 8 40 %, 16 55 %, 32 70 %, 64 85 %, 128 100 %. Never below 5 %.
- **Learning**: a move of the slider or a brightness key (`Brightness.set_percent`
  / `step`, which tell the hooks; the automatic `set_auto` does not) is stored
  1.5 s later as a point (light, per cent) in
  `~/.local/state/kite/autobrightness.json` (with the unit; points of the other
  unit are ignored). A new point replaces points within half a doubling of its
  light, forces brighter-light points to be at least as bright and
  dimmer-light points at most as bright, and at most 8 points are kept
  (oldest dropped). The curve is the owner's points plus the default anchors
  squeezed between them, joined linearly: monotonic by construction.
- **Changes** (rewritten 2026-12-04, kite-shell 2.0.6, after the Fujitsu's sensor
  flipped between 0 and 8 lux every few seconds and the screen followed every flip):
  as Android's AutomaticBrightnessController, the brightness follows an "ambient"
  light that moves only when both the 2 s and the 60 s time-weighted mean of the
  readings (sum(lux x seconds) / seconds; owner's window) have stayed past a band
  round it (+10 % / -20 %, at least 1 lux) for 4 s (brighter) or 8 s (darker).
  Brighter follows the 2 s mean (one step), darker the 60 s mean (steps over about a
  minute). A target within 3 per cent of the last one is ignored; brightening fades
  over 1 s, dimming over 3 s. A recorded 2-minute trace of the flicker, replayed for
  12 minutes: 9 swings before, 1 settling change after (`test_autobright.py`).
  Battery: a check every 2 s only while the newest reading is outside the band
  (about 11 a minute in that flicker, none in steady light), plus the fades. Brightness is set as `media.py` does (logind `SetBrightness`, then
  the fallbacks).
- **Battery cost**: nothing without a sensor or with Auto off. Otherwise no
  polling and no idle timer: wake-ups are sensor changes (only while claimed),
  `PrepareForSleep`, the lock name, the dim file, and the short fade. Not
  yet handled: the screen switched off by the compositor (DPMS) on mains
  while unlocked and undimmed still keeps the sensor claimed. Real cost needs
  the Fujitsu to measure.
- Tests: `tests/shell/test_autobright.py` (pure logic). Not yet tried on
  a screen, in the VM (no sensor there, so it must show nothing) or on the
  Fujitsu.
- **Calibrate and Reset** (owner, 2026-12-07; Settings > Display > Brightness,
  `kite-shell-action auto-brightness calibrate|reset|measure`): Calibrate takes
  the brightness now as right for the light now, drops the learnt points and
  slides the whole default curve along the light scale (`shift` in
  autobrightness.json, log2 units; owner points live on the slid scale);
  beyond the curve's ends one point holds it. Reset forgets points and shift.
- **The front camera where there is no sensor** (owner, 2026-12-07, after his
  Windows tool for the Yoga Slim 7): `kiteshell/camlight.py` finds the first
  colour camera in sysfs (infrared cameras and metadata nodes left out),
  checks it is free (another app streaming = not touched, exit 3), sets manual
  exposure with v4l2-ctl, aims a 320 x 240 YUYV frame at mid grey (up to four
  frames) and prints log2(mean / seconds); the camera's own exposure settings
  are put back. autobright uses 2 ** value as unit `camera`
  (`DEFAULT_CAMERA`). Off until switched on (the switch defaults off without a
  sensor). Read ONLY at sign-in, unlock, wake and Measure now; not at undim,
  no timer. **Battery**: about 1 to 2 s of camera per reading, nothing
  in between. Cameras without
  `exposure_time_absolute`/`auto_exposure` controls or without YUYV give no
  reading (logged); whether the Lenovo's 04f2:b7f5 colour node behaves is not
  known yet.
  - **Tried on the Fujitsu (FARQ27011), 2026-12-07** (it has a sensor, so the
    program was run by hand): 1.7 s a reading on the front camera; both
    cameras' settings came back unchanged. Two fixes came from it:
    - **Exposure put back first**, then auto exposure: with auto back on, UVC
      marks the exposure inactive and ignores the write (both cameras were
      left at the measured exposure before).
    - **Which camera** (tablets have one on the back, which reads the table):
      `find_camera` ranks by name (front/user wins, rear/back/world loses),
      then the firmware's `physical_location/panel` (front/back), then built in
      over removable; still level, the smallest largest picture wins (rear
      "FJ 5M Camera" 1920 x 1440 loses to front "FJ Camera" 1280 x 720; names
      and panel ("unknown") say nothing there). Only that last step runs
      v4l2-ctl, and only in the measuring process: the shell and Settings ask
      `any_camera()`, sysfs only.
- **Light from: the sensor or any camera** (owner, 2026-12-07): where a
  computer has more than one source, Settings > Display > Brightness offers
  "Light from": the light sensor, then every camera by name
  (`camlight.named_cameras()`: the label up to its first colon, " 2" for a
  second of the same name; node numbers can change between starts).
  `auto_brightness_source` in `[kite-shell]`: `sensor` or `camera:NAME`;
  missing = the sensor, else the camera that faces the user; the older plain
  `camera`, or a camera that has gone, means that one too. Each camera has its
  own curve (unit `camera:NAME`), which starts from the older one-camera curve. The sensor is
  followed all the time; the camera is read at sign-in, unlock, wake and
  Measure now. The shell switches at once (lets go of the old source, reads
  the new one). `autobrightness.json` keeps one curve per unit
  (`{"curves": {"lux": .., "camera": ..}}`; the older one-curve file is read).
- **Calibrate covers every source** (owner, 2026-12-07): the source in use is
  calibrated as before, then every other one is read once (the sensor
  claimed for 1.5 s; each camera 1 to 2 s, one after another) and its curve
  slid to the same brightness.
  Reset forgets every source's curve. Tried live on the Fujitsu: the switch
  took a camera reading 0.1 s after the setting changed; Calibrate wrote both
  curves.
- **Open:** the Fujitsu's own light sensor (`acpi-als`) reads 0 lux
  (iio-sensor-proxy and the raw value, also while claimed) in a room the
  camera reads as dim but lit, so auto brightness there has nothing to go on; choosing the camera there works round it.

## Speaker enhancement (2026-12-04)

`/usr/lib/kite/shell/kite-speaker`, started by the user unit
`kite-speaker.service` (wanted by `pipewire.service`, bound to it). Built-in
laptop and tablet speakers played flat sound thin, harsh and quiet; Windows
hides that with the maker's processing (Waves MaxxAudio on the Fujitsu Q7311,
Dolby on many Lenovos), whose presets Linux cannot use. KiteOS puts its own
filter in front of the built-in speaker only.

- **Where:** only on a portable chassis (SMBIOS chassis type 8-11, 14, 30-32)
  with an ALSA sink that has a port of type `Speaker`. Desktops (a "Speaker"
  there is a line out), headphones, Bluetooth and HDMI are never filtered.
- **How:** a `pipewire -c` client running `libpipewire-module-filter-chain`,
  config written to `$XDG_RUNTIME_DIR/kite/speaker.conf` at each start. Its sink
  is a WirePlumber **smart filter** (`filter.smart.target` = the speaker's
  `node.name`), so apps keep choosing "Speaker" and WirePlumber links the filter
  in front of it. Graph: two `bq_highpass` per channel (24 dB/oct), shelves and
  peaks (`bq_*`), then swh-plugins' `sc4` compressor and
  `fastLookaheadLimiter`, stereo-linked. Without swh-plugins the EQ still runs,
  turned down by its largest lift so it cannot clip.
- **Shared output:** with UCM (SOF laptops) the speaker is its own sink and the
  program `exec`s the filter. Without UCM the speaker and headphone socket are
  one sink with two ports: the program stays, follows `pactl subscribe`
  (events) and sets `filter.smart.disabled` in the `filters` metadata while the
  headphone port is chosen.
- **Profiles:** `/usr/share/kite/audio/speakers/general.conf`, or the first
  `*.conf` whose `match =` (a quirks-style "maker|product|family" pattern) fits
  the computer. `general.conf` is built from Dolby's tuning on 17 ThinkPad and
  ThinkBook models (shape calculated from public impulse recordings; only the
  shared shape is used) and the Fujitsu lesson below.
  The owner's Fujitsu Q7311 was measured with its own microphone (a profile
  made from it was compared with the general one and the owner chose the
  general one, so the Fujitsu has no profile of its own): almost nothing below 400 Hz (so lifting deep bass only drives the
  limiter into distortion, heard as harshness), a plateau 800 Hz-3 kHz, a dip
  at 4 kHz and a bright, harsh 8-10 kHz. A new model: measure it the same way
  (tones with the filter off, `filter.smart.disabled`), write a profile with a
  `match =` line, keep lifts at 6 dB or less (a test checks).
- **Sound modes (2.0.8):** `/usr/share/kite/audio/modes/{music,movie,voice}.conf`
  go on top of the profile (their EQ is added, other keys win). Shaped from
  Dolby's Movie and Voice curves against Music on the same ThinkPads (median):
  Voice cuts 250-400 Hz by 6-10 dB, adds 0.5 dB from 630 Hz to 3 kHz and takes
  1.5-2 dB off 8-10 kHz, with a firmer compressor; Movie takes 2 dB off 250 Hz,
  adds about 1 dB around 1.6 kHz and 1.5 dB off the top, with a gentler
  compressor. Dolby's virtualiser and leveller are not in those recordings
  (they capture the EQ only): **widening** (`widen`, mid/side with two `mixer`
  nodes) and **virtual bass** (`vbass`: the bass below the speaker's limit is
  band-passed, rectified with `abs` so its overtones remain, filtered and mixed
  back in) stand in for the first. Music: widen 1.25, vbass 0.7; Movie 1.45,
  0.8; Voice none.
- **Volume leveller (2.0.8):** a second `sc4` before the main compressor,
  RMS, attack 150 ms, release 2.5 s, threshold -32 dB, ratio 4, makeup 8 dB, as
  Windows' Loudness Equalization does it. PipeWire's `ebur128` + `lufs2gain`
  (with the gain fed to `linear:Mult` through a `clamp`) works too, but cost 4 %
  of a core on the Fujitsu, so it was dropped.
- **Never the default output:** the filter's sink has `priority.session = 0`;
  without it WirePlumber made the filter the default output when the owner's
  Bluetooth speaker went away.
- **Settings:** Sound > Speaker enhancement (shown only where there is a
  built-in speaker), then Sound mode and Volume leveller while it is on. They
  run `kite-speaker set on|off`, `mode music|movie|voice`, `leveller on|off`;
  the choices go to `~/.config/kite/speaker` ("key = value"; 2.0.7's bare
  "on"/"off" is still read) and the unit is restarted or stopped.
- **Battery:** one PipeWire client, about 10 MB, 0 % CPU with nothing playing
  (it sleeps with the rest of PipeWire); while playing, about 1 % of one core
  (Fujitsu Q7311 in Battery saver: 0.20 s of CPU in 20 s of sound, from
  /proc/PID/stat). Nothing polls. 2.0.8, same way: Music 1 %, Movie 2 %, each
  with the leveller too; about 18 MB with every block on.

## Microphone noise reduction (2026-12-04)

kite-shell 2.0.9: `kite-mic` + `kite-mic.service` (started through the same
`pipewire.service.wants` link as the speaker) put PipeWire's echo-cancel
module, with the WebRTC audio processing that browsers use for calls
(`aec/libspa-aec-webrtc`, in libspa-0.2-modules; nothing to install), in
front of the computer's own microphone.

- **Which microphone:** an ALSA source with a port whose name or description
  says internal / Digital Microphone / dmic / built-in, and not headset,
  headphone, line or dock. On the Fujitsu Q7311 (SOF UCM) that is "Mic1,
  Digital Microphone"; "Mic2, Stereo Microphone" is the jack. Headsets and
  Bluetooth microphones are left alone.
- **Smart filter:** the source `kite.mic.input` carries `filter.smart` aimed at
  that microphone, so an app recording from it is sent through the filter
  (checked with `pw-record --target <mic>`). `priority.session/driver = 0`, so
  it is never the default device; Settings and Quick settings hide every
  `kite.mic.*` node (`pactl.is_own_filter`).
- **What it does:** noise suppression + high-pass on, gain control off (apps
  set their own level), mono. Echo cancellation is not wired: calls in
  browsers and call apps already cancel echo, and `monitor.mode` (the default
  output's monitor as the reference) kept the microphone running whenever
  music played.
- **Battery (the hard part):** the capture stream is `node.passive` and the
  module's reference playback stream has `node.autoconnect = false`. With the
  reference linked to a playing output, or in monitor mode, the microphone
  stayed RUNNING and the filter cost about 9 % of one core with nobody
  recording. As shipped: microphone IDLE/SUSPENDED and 0 CPU with nobody
  recording; about 5 % of one core while an app records (stereo was 9 %).
  Measured on the Fujitsu in Battery saver from /proc/PID/stat.
- **Settings > Sound:** Input card, "Noise reduction" switch, shown only where
  there is a built-in microphone; `kite-mic set on|off` writes
  `~/.config/kite/mic` ("enabled = on|off", on by default) and restarts or
  stops the unit.

## Headphone correction (2026-12-04)

kite-shell 2.0.10: `kite-headphones` + `kite-headphones.service` (the same
`pipewire.service.wants` link) put AutoEq's correction for the headphones in
use in front of them, so they sound neutral (Harman target).

- **Data:** AutoEq (github.com/jaakkopasanen/AutoEq, MIT, Jaakko Pasanen).
  `scripts/pack-autoeq.py <checkout>` keeps one correction per model, from
  the most trusted measurer that has it (oratory1990, crinacle, Rtings,
  Innerfidelity, Headphone.com Legacy, then the rest A-Z), and writes
  `/usr/share/kite/audio/headphones.tsv.gz` (3,970 models, 247 KB) plus
  `headphones.LICENSE`. The script's header says how to fetch only the text
  files (about 21 MB) instead of the 4.4 GB repository. Re-run it now and
  then to pick up new models.
- **Which headphones:** the default output, when it is a Bluetooth output or a
  wired output whose active port is Headphones/Headset. Bluetooth names are
  matched to the list: the same name, or a single model whose name ends with
  it ("WH-1000XM4" is Sony WH-1000XM4), after dropping an owner's name
  ("Iwan's AirPods Pro"). Bluetooth speakers call themselves headsets too
  (the OontZ does), so nothing is applied unless the name matches or a model
  is chosen. Wired headphones are anonymous: the model is chosen.
- **Choices:** `~/.config/kite/headphones`, "<Bluetooth address | wired> =
  <model | off>"; no line = recognise by name. `kite-headphones set <model> |
  off | auto` writes it and sends the service SIGHUP.
- **Running:** the service follows `pactl subscribe` (server, card and sink
  events; nothing polls) and runs a filter-chain (linear preamp + AutoEq's
  peaking/shelf biquads, per channel) as a smart filter on that output only
  while it has a correction; `filter.smart.before = [ "kite-speaker" ]`.
  Two smart filters on one sink do not chain (checked); they never meet,
  because the speaker filter steps aside while headphones play.
- **Settings > Sound:** Output card, "Headphone correction" row while the
  output is headphones (or Bluetooth), with the model and how it was found;
  "Choose" opens the searchable list (Recognise by name, Off, every model).
- **Battery:** about 1.3 % of one core while playing (10 biquads, Fujitsu in
  Battery saver), 0 while quiet; the watcher costs no CPU between events.
  Not yet heard on real headphones (the owner had none to hand).
- **Boost (kite-shell 2.1.11, 2026-12-08):** Galaxy Buds Pro played quietly
  on the Fujitsu with everything at 100 % (SBC, hardware volume at the buds'
  maximum, the signal peaking near 0 dBFS): the buds themselves cap the level.
  `kite-headphones boost 0|3|6|9|12` (Settings > Sound, "Headphone boost",
  shown while the output is headphones and swh-plugins is installed) keeps a
  per-device level in `~/.config/kite/headphones-boost` ("<key> = <dB>"). The
  filter then runs even with no correction: the per-channel chain ends in the
  speaker enhancement's fast look-ahead limiter, stereo-linked, its input
  gain as the boost and its ceiling at -1 dB. Measured at the buds: a -20 dB
  tone came out at -14.0 with +6; a -3 dB tone was held at about -1. About
  1 % of one core while playing, 0 while quiet. Measuring tip: WirePlumber
  moves a capture of a sink that has a smart filter to the filter's own
  monitor (before the filter); link `pw-record` (node.autoconnect=false) to
  the sink's monitor ports by hand.

## State and open points

**2026-12-05: Now Playing on the lock screen (owner, on the Fujitsu, uncommitted).**
`kitelock/ui.py` `MediaCard`: cover (56 px, 7 px corners), the player's name, title,
artist, previous / play-pause / next, on a dark glass card (8 px corners, 400 px wide,
84 px above the bottom so it clears the corner row; set in code because GTK 3 ignored
the CSS margin on the event box). Bottom middle on both stages; the card keeps its own
presses, so touching it does not bring the sign-in up. `kite-lock` follows
`kiteshell.mpris.Players` (the same choice of player as quick settings) from lock to
unlock only and calls `Screen.set_media()`; the login screen never makes the card.
Covers are read only from `file://` (the lock screen fetches nothing from the
internet). **Battery**: D-Bus signals only while locked (no position, no polling); one
cover decode per new track. Checked in a preview window with a stand-in MPRIS player:
card appears, Pause reaches the player and flips the icon (tests/shell/test_lock_media.py).
Not yet seen on a real lock with Music or Brave playing.

**2026-12-05: Terminal right-click Copy and Paste (owner, uncommitted).** The menu's
items named `win.*` actions, but a popped-up `Gtk.Menu` is not inside the window, so
GTK found no action and greyed every item out (shown with a probe: detached
insensitive, attached sensitive). An action name also overrides `set_sensitive`, so
Copy could not be greyed out with nothing selected. The items now call the window's
functions directly, the menu is attached to the terminal, and it is destroyed after use.

**2026-12-04: taskbar edges (owner, on the Fujitsu at 1.25 scale, kite-shell 2.0.11).**
Wallpaper showed under and above the taskbar. Under: the on-screen keyboard's
lift spacer below the bar was shown at 0 px, and GTK 3 gives every visible
widget at least 1 px, so the layer surface was 41 px with the 40 px bar on top
(Wayfire list-views: height 41, y 823); the spacer is now shown only while it
lifts. Above: the theme clips backgrounds to the padding box, so the bar's
see-through 1 px top border (8 % white) showed what was behind the taskbar;
`.panel-bar` now has `background-clip: border-box`. Measured from grim pixel
rows: surface 40 px at y 824, last rows taskbar grey, top row 49,49,49.
Test: tests/shell/test_panel_spacer.py.

**2026-12-04: headphone correction (on the Fujitsu, kite-shell 2.0.10).** See
"Headphone correction". Built and checked with silent playback and tests; no
headphones to hand, so the sound itself is still to be heard.

**2026-12-04: microphone noise reduction (owner, on the Fujitsu, kite-shell 2.0.9).**
See "Microphone noise reduction". Next: headphone correction (AutoEq).

**2026-12-04: sound modes, leveller, widening, virtual bass (owner, on the Fujitsu,
kite-shell 2.0.8).** See "Speaker enhancement". The owner asked for all of it; listened
to every mode and the leveller ("all good", "sounds good"). The EBU R128 leveller was
replaced by a slow compressor after measuring 7 % of a core for Movie with it.

**2026-12-04: speaker enhancement (owner, on the Fujitsu, kite-shell 2.0.7).** See
"Speaker enhancement". Tuned with the owner by ear, then from a microphone measurement
when the ear could not find the harsh band; the general profile from Dolby's ThinkPad
curves. In a three-way listening test (measured Fujitsu profile, general, flat) the owner
chose the general one, then also preferred it to a version with the treble cut by 4 dB
("more natural and clean"), so no Fujitsu profile ships. Lesson: during the session the OontZ Bluetooth speaker reconnected and took over
as the default output, which looked like "the filter is silent"; check
`pactl get-default-sink` before blaming the filter.

**2026-12-04: icons (owner, on the Fujitsu, kite-shell 2.0.6).** Rotation lock redrawn
(a phone, or a padlock of the same rows 4-11, between two turning arrows,
`s_turn_arrow`); Auto brightness has its own `kite-brightness-auto` (a sun with an "A");
Best performance is a full-size outlined bolt (`rpoly` rounding is for convex shapes and
had shrunk the bolt to 8 px).

**2026-12-04: arrows and Files' icon column (owner, on the Fujitsu, kite-shell 2.0.5).**
`kite-icons.py` turns one up-arrow (and one chevron) round (8, 8); drawn on pixel centres
(x 8.5), the 180° and 270° turns landed on 7.5, so Back sat a row above Forward and Down a
column left of Up. `turn_on_centres()` moves those two turns back 1 px across the shape.
Files: the tab icon, Back, New and the side bar's icons start on one column, 22 px from the
window's edge (address and command rows padded 14 px on the left, the side bar's list 2 px).
Measured in a probe window (all four at x 107) and tried on the Fujitsu.

**2026-12-04: Files, two-line names and drag to pin (owner, on the Fujitsu, kite-shell 2.0.4).**
Names under icons in Files stop at two lines with "…" at the end (`hug.MAX_LINES = 2`),
cut by Pango (`view.grid_layout`: WORD_CHAR wrap, END ellipsis, height -2) and drawn by
`HugText` itself, because GTK 3's text cell cannot wrap and ellipsize at once; the old
middle cut by character count (`names.short_name`, sized for three lines) let a long name
without spaces run on. The tooltip shows only when Pango cut the name. The sidebar takes a
folder dropped in the gap between rows (6 px at each row edge, `sidebar.pin_zone`) or
under the list as a bookmark (`add_bookmarks`, folders only, no duplicates); an "Add to
bookmarks" row stands lit at the end of the list while the drag is there; a drop on the
middle of a row moves or copies as before. Tried on the Fujitsu by hand before release.
No cost on battery: nothing runs except during a drag.

**2026-12-04: Fujitsu ARROWS Tab Q7311/FB (FARQ27011) test device (owner, live USB, 2.0.0).**
Tiger Lake i5-1145G7 detachable tablet. Found fine as it is: both USB/UVC cameras
(Realtek 0bda:56a7 rear, Chicony 04f2:b6a0 front), the Wacom 056a:5231 pen and touch
(pressure, palm rejection, side button), the DMIC. Intel ISH iio sensors (accel_3d,
incli_3d, dev_rotation, magn_3d, gyro_3d, gravity, acpi-als ...). The keyboard
(ITE 04f3:307b) is removed and re-added on detach and "Intel HID switches" sends
`SW_TABLET_MODE`. Battery is `CMB1` with `charge_*`, no `energy_*`. Only backlight:
`intel_backlight` (raw, max 91428). Fixed in kite-shell 2.0.3 (code only; the
sensor, rotation, pairing and brightness parts can only be confirmed on the tablet):
- **Brightness did not stick**: the file was `root:root 0644` although the user is in
  `video`, so the shell's write failed and the next read showed 100 %. No KiteOS rule
  set the group; only brightnessctl's own (it did not apply here). New
  `70-kite-backlight.rules` (kite-shell): every backlight, on `add` and `change`,
  `chgrp video` and `chmod g+w`; the postinst triggers it for a screen already there.
  The shell now sets brightness through **logind** first
  (`Session.SetBrightness`, no file permission), then a file write, then brightnessctl;
  a refusal is logged (`kiteshell.media: brightness: could not set ...`) and the real
  value is shown again. A test folder (`KITE_BACKLIGHT_DIR`) is still written directly.
- **Battery by type**: `kite-tasks` used a `BAT*` glob; now type Battery, scope not
  Device, percentage from `capacity` or `energy_*`/`charge_*`. The rest (kite-power,
  Settings, idle) already selected by type; `idlepolicy` also takes `USB_*` (USB-C)
  chargers as mains.
- **Bluetooth pairing in Quick settings**: it called `Pair` with no BlueZ agent, so
  BlueZ refused any device that needs a confirmation (a speaker), and it never
  trusted or connected afterwards. Now the page registers an agent (`KeyboardDisplay`)
  while it is open, asks inline (compare a code, type a PIN or passkey; Pair/Cancel
  above the list), then Pair, Trust, Connect, as Settings does. Unregistered when the
  page closes; a question left open is refused.
- **wireless-regdb** (12 kB) in `kite-base.list.chroot` and a kite-shell dependency.
- **Auto-rotate and tablet mode** (`kiteshell/tablet.py`, see KEYBOARD.md): the tablet-mode
  switch is read as an evdev event (a udev rule gives the user read access to switches),
  fallback to "no keyboard" only for chassis 30/31/32 (inotify on /dev/input); iio-sensor-proxy
  (35 kB, kite-shell dependency) is claimed only while rotation is on; the built-in
  screen is turned with `[output:NAME] transform` and touch and pen devices are mapped to
  it (wlroots turns touch only for a device mapped to an output; Wayfire maps none by
  default). A Rotation lock tile appears only with an accelerometer.
- **Headset microphone**: Settings > Sound hides an input whose active port says
  "not available" (nothing in the jack) unless it is the default.
Open on the tablet: see the commands in the hand-off report of this session.

**2026-12-04: on-screen keyboard (owner).** A Keyboard tile in quick settings
(`[kite-shell] osk = true`) starts `kite-osk`, which slides a touch keyboard up
when a text field gets the focus and away when it leaves (GTK, Brave, the
Start menu). Own program over Wayfire 0.9's stock `input-method-v1` plug-in
(text-input-v3 in, `commit_string` and virtual-keyboard out; no input-method-v2
in 0.9), plain ctypes, nothing new installed. Exclusive zone shrinks maximised
windows (floating ones are not moved). Not tied to tablet mode yet: hook
`osk.set_condition()`. The plug-in is kept loaded whenever kite-osk is installed
(programs bind text-input at start), so sign out and in once after updating.
About 59 MB resident while on, no wake-ups. Touch not tried (no touch screen in
the VM). Details: [KEYBOARD.md](KEYBOARD.md).

**2026-12-04: on-screen keyboard, Automatic (owner).** On any computer with a touch screen the
keyboard is on while no physical keyboard is attached (USB and Bluetooth count; a laptop's own
keyboard never changes), as well as in tablet mode. `[kite-shell] osk_auto` (missing: on;
Settings > Keyboard > On-screen keyboard) turns it off. While Automatic is in force the Keyboard
tile forces the keyboard for the session only; the next keyboard attach or detach (or a tablet-mode
change) hands control back. The one inotify watch on `/dev/input` is shared with the tablet-chassis
fallback and runs only with a touch screen and Automatic on; a computer without a touch screen runs
nothing; rotation still follows tablet mode only. While a text field is active a key on a physical
keyboard hides the board until the next field, through Wayfire 0.9's `grab_keyboard` (every key and
modifiers event is passed back to the application unchanged; the board's own virtual-keyboard keys
are told apart by (key, time)); `KITE_OSK_NOGRAB=1` turns the grab off. Battery: one inotify watch
only on a touch-screen computer, two extra messages per key press while kite-osk runs, no wake-ups
otherwise. Details and the Wayfire source check: [KEYBOARD.md](KEYBOARD.md).

**2026-12-03: a drag raises the window under it (owner).** Hold a drag (a
file, text, a picture: anything dragged with the Wayland data device) over
the part of a window that shows from behind others and after 700 ms (the
taskbar's `DRAG_RAISE_MS`) that window comes to the front; the drop lands
where the pointer is. New compositor plug-in `kite-drag-raise`
(kite-wayfire-plugins 0.5.10), put in the plug-in list by kite-shell-config
(`OWN_ADDONS`, after `move`) when installed. It listens to wlroots' seat
`start_drag` and the drag's `focus` (the surface under the drag, which Wayfire
sets during a drag), never to every motion: nothing runs while nothing is
dragged, and during a drag only a few comparisons per surface change and one
one-shot timer. Same rule as the taskbar (`src/kite-drag-hover.hpp`, checked by
`meson test` drag-hover): moving inside the window keeps the timer, another
window restarts it, the desktop or a panel stops it, one raise per stay, the
window the drag started in never comes up. Only raised
(`wf::view_bring_to_front`), never focused, so the keyboard and the drop are
undisturbed. Not for: layer-shell surfaces, pop-ups, windows kept above or
below; a drag between two X11 apps (Xwayland keeps it to itself; a Wayland
drag over an X11 window does work); touch drags are wired but not tried.
Proven in the rig with a two-window GTK test (raise after the hold, drop in
the raised window; a 300 ms pass raises nothing; without the plug-in nothing
rises).

**2026-12-03: release decided (owner).** v2.0.0 goes out from
`v2.x` as a **full release** (not a pre-release) that is **not
marked latest**; `main` (1.x, latest 1.6.0) is not touched or merged. 1.x
and 2.x are separate lines (owner's rules, 2026-12-03). `kite-update` reads
the installed major from the desktop package (kite-shell 2.* on 2.x,
kite-desktop 1.* on 1.x; the higher major wins; neither installed is an
error) and picks from GitHub's release list (drafts, pre-releases and
malformed tags skipped, `v1.6.10` > `v1.6.9`), updating only packages newer
than the installed ones. 2.x (`FOLLOW_MAJOR = None`, kite-system 1.5.0)
takes the newest release of its major or any later one, so a v3 would reach
2.x computers by update, and never an older major (v1.* ignored). 1.x
(`FOLLOW_MAJOR = 1`, kite-system 1.3.4 in v1.6.1, branch
`v1-kite-update-major`) stays on v1.*. A later major that must not be
reached by update pins the line before it with that one constant. 2.0 is
installed from its ISO, never by `kite-update` or by hand with apt. 1.x computers on 1.6.0 or older still follow
GitHub's "latest", so "latest" stays on the newest 1.x: release v1.6.1
first, then publish v2.0.0 not marked latest (the Build ISO workflow does
`--latest=false` for a release it creates; a release made by hand needs
`gh release create v2.0.0 --latest=false ...` or `gh release edit v2.0.0
--latest=false`) and check `/releases/latest` still answers v1.6.1. `gstreamer1.0-plugins-bad`
stays on the ISO (+160 MB: VA-API hardware decoding, MPEG-TS/PS, AV1).
**Changed 2026-12-03 (owner: "from now on mark v2 as latest"):** from v2.0.2
the newest 2.x release is GitHub's "latest" (the Build ISO workflow creates a
non-v1 release with `--latest`, a v1.* one with `--latest=false`; a release
made by hand uses `gh release create vX.Y.Z --latest ...` for 2.x and
`--latest=false` for 1.x). A 1.x computer on 1.6.0 or older, whose
`kite-update` still follows "latest", would now be offered 2.x packages;
1.6.1 and later pick from the release list and stay on 1.x.

**2026-12-03: Video and Music, VLC off the ISO.** `kite-video` and
`kite-music` are the default players (see "Video and Music"); VLC is in App
Centre only. Open: hardware decoding (VA-API), the GL picture path and CPU on
the Chromebook and the Yoga are not measured (the rig has no GPU); the
`gstreamer1.0-plugins-bad` size (+160 MB) is the owner's call; embedded
picture subtitles (DVD/Blu-ray VobSub, PGS) are skipped, not shown (done
27 December 2026: docs/lessons/picture-subs.md).

**2026-12-02, 23:40: owner's plan to finish.** When the icon agent is done
(dark-mode icon boost on dark surfaces only — mixed: shell/title bars only —
and Papirus removed): run one audit/check-and-fix pass (economical), commit,
push, then RELEASE v2.0.0 from branch v2.x WITHOUT merging into
main: the owner wants 1.x (main) and 2.x to exist side by side until he is
sure about v2. Before tagging, check how kite-update and build-iso.yml pick
releases (1.x machines must NOT be moved to 2.0 automatically: mark the 2.0
release as a pre-release or otherwise keep "latest" on 1.x, and say so in the
notes). Notes: docs/release-notes/2.0.0.md. Done today: dark/mixed modes
(52ec39c), settings portal on the ISO (70d9fbc), compositor 0.5.9 on
kite2-iwan. Owner asked to use fewer tokens. First item of the audit (owner):
KiteOS styling and window decoration for GTK 4 apps too (gtk-4.0/gtk.css:
title bar, 46 px edge-to-edge caption buttons, tabs, accent, light/dark/
mixed); seen on pavucontrol, which still had the stock title bar. Watch
GitHub builds for stalls (investigate, cancel, fix, rerun). Also before the
release (owner): more desktop wallpapers and more login-screen backgrounds
(original artwork in artwork/, light and dark variants that suit each mode,
sized for 1366×768 up to 4K, kept light on the ISO). The owner is happy for
the styles to take inspiration from anything on the web (current wallpaper
trends: soft 3D shapes, glass, gradients, minimal landscapes), but every
picture must be KiteOS's own work: no copied images or traced designs.

**2026-12-02, 22:30: phase 2 started (owner): dark mode + mixed mode.** Dark
applies to KiteOS and non-Kite apps (GTK3/GTK4/Qt/Electron via the portal),
accent on a dark base; mixed = shell and title bars dark, app content light;
toggle in quick settings (and Settings > Appearance). Contract: `kite-shell
theme_mode` light|dark|mixed, `theme_shell` light|dark, compositor colours
written via kite-shell-config. Three agents: A engine/other apps/toggle, B
shell + KiteOS app styles, C compositor (0.5.9). Also running: loose ends
(polkit skip-line postinst — done in postinst —, tab strip "+"/arrows,
installer sidebar text scale, live screen-off, 50 px tab tear-out
tolerance) and ISO run 46906000862. Lock/login redesign 94fd3ef is on kite2-iwan.

**2026-12-02, 21:45 (HEAD dbb7e74).** Committed since 2.0.0 notes: shared app
host, footprint report (docs/FOOTPRINT-v1-v2.md), bell centred, taskbar apps
from all desktops + desktop names in hover previews, Task view keeps tiles
across every desktop switch (empty ones too), round close button on Task view
tiles, caption buttons edge to edge (kite-wayfire-plugins 0.5.8, .deb built
locally), drag and drop between windows (tabs move between windows of one
app; rig-drag test tool), drag-hover over a taskbar button raises the app.
Owner decisions today: keep Terminal Ctrl+Shift+T/W, folder-named tabs, Text
Editor command row, sticky keys on by default; open: whether a tab dropped
outside a strip should always open a new window. Running when written
(uncommitted in the worktree): (1) Run as administrator — rig-logind stand-in,
gir1.2-polkit-1.0 in the rig, Task Manager message on 126/127, then
fingerprint/face first in the admin prompt with "Use password instead"
(PAM for polkit-1); it will install 0.5.8 + HEAD on kite2-iwan; (2) lock and
login screens: smooth cached acrylic blur, card-less Windows 11-style sign-in
(big clock first on the lock screen); (3) installer: live session never
sleeps, installer inhibits sleep, confirm dialog not clipped, then a full
KiteOS restyle of Calamares (sidebar like Settings, cards, type scale, taller
window) — the ISO VM test last failed at "install did not finish within an
hour" because the live system slept. Next: commit each, refresh kite2-iwan,
rebuild the ISO (gh workflow run build-iso.yml --ref v2.x) and
watch the VM test; then the Chromebook. Small follow-up: gtk-apps.css still
oversizes the tab strip's "+" and scroll arrows.

**2026-12-02, 01:40 (checkpoint 38, 5-hour limit at 95 %).** Done since
checkpoint 34: all five audits plus a sixth, the XFCE settings gap
(`docs/audit/1`–`6-*.md`); Task view click-to-close and shell-owned desktop
keys; every icon given the folder's pop; quick settings 326 px, 40 px tiles,
equal sliders, now-playing card (`kiteshell/mpris.py`), Show desktop sliver,
bell in the clock group; compositor fix round (kite-wayfire-plugins 0.5.0);
lock/login/installer fix round. Still running when the limit came (if cut
off, resume each with SendMessage): shell fix round (all A2, A3 shell items,
A1 shell items, plus the compositor's and login round's asks: gestures
h-begin, accent and text scale for the overlays, Task view arrows,
QT_QPA_PLATFORMTHEME, wallpaper.py accent), apps fix round (all A4, A3-3,
A1-1 date and time, one-design in apps), system-side gap build (power
button, low battery, idle sleep, docked lid, NM secret agent, earlyoom A1-6).
Next: Settings-pages gap build once the apps round is done (all must and
should gaps in `6-settings-gap.md`, owner said "must and should"); A1-12
shared default account picture (Start + Settings); merge the audit files into
`docs/AUDIT-desktop2.md`; re-look; refresh kite2-iwan; four small 1.5.16
losses (A1-5, A1-7, A1-8, A1-10) to put to the owner to accept.
System-side gap build FINISHED (power button card, low battery, idle
dim/sleep via `kite-idle-sleep` + `~/.config/kite/idle.conf`, docked lid via
UPower LidIsClosed, NM secret agent `kiteshell/secrets.py`, earlyoom list).
For the Settings-pages build: Battery rows "Put the computer to sleep after"
(battery / plugged in → `SLEEP_ON_BATTERY` / `SLEEP_PLUGGED_IN`) and "Dim
the screen on battery" (`DIM_ON_BATTERY`), restart kite-idle after saving;
a "When I press the power button" choice (needs a new key; today fixed to
ask); 802.1X/VPN pages set secret flags 0 or 2; the ISO needs VPN plug-ins
(`network-manager-openvpn-gnome` pulls many packages: ask the owner); a
separate screen-off time on mains (wayfire.ini dpms_timeout) is still open.

**2026-12-02, 00:30 (checkpoint 34).** All build packages done, integrated
and committed. Running: the full audit (five Opus reviewers writing
`docs/audit/1-install-e2e-regressions.md`, `2-shell.md`,
`3-windows-fluid.md`, `4-settings-apps.md`, `5-lock-login-one-design.md`);
fixes from the owner: Task view closes on a click on empty space, switching
desktops "gets weird" (to reproduce), folder icons redrawn (Fluent style),
desktop icon labels look smeared (text shadow; not yet assigned). Next:
merge the audit files into `docs/AUDIT-desktop2.md`, fix rounds by file
owner, re-look, short list for the owner.

**2026-12-02, 00:05 (checkpoint 31 and later).** Since 20:45 also done:
Files round two (tabs, Explorer rows, Open with, `computer:///`, `trash:`,
`--properties`), quick settings to the reference (narrow, 20 px icons,
choosers, battery line opens Settings), slight button gradients, soft
shadows on the panel's pop-ups, kite-switcher (Alt+Tab) and kite-peek
(hover previews, wired to the taskbar and the swipe), App Centre like a
store, desktop icons and menus, the audit plan with regression inventory and
overflow stress test (`docs/desktop2-briefs/Z-audit.md`). Resumed after the
limit at 00:05: desktop (Home icon, menu shadow), Task view (search,
desktops), package B (shadows on Start/OSD/notifications, Start first
click), kite-peek's shadow band. Then: the full audit. The block below is
the 20:45 state.

**2026-12-01, about 20:45 (checkpoint 25 and later).** Current state; the
blocks below it are history.

Done and committed: every package A-H2 and G, XFCE removed (kite-shell 2.0
is the desktop; H1 proved install, boot, login, upgrade in containers), our
compositor plug-ins (kite-animate, kite-decor, kite-place,
kite-scale-titles, package kite-wayfire-plugins 0.4.0), icons at vividness
3 and complete, Windows 11 shapes with radius by size and pills where they
fit, check boxes and radios to the owner's reference, quick settings to his
Windows 11 reference with Wi-Fi/Bluetooth/output choosers, no title-bar
lines, the owner's 19-rule UI checklist (section above).

In progress when this was written (Opus agents, each with a brief in its
first message; resume by SendMessage, or start a new agent from the brief
files and this list): Files round two (`docs/desktop2-briefs/F1b-*`), desktop
icons and right-click menu, Alt+Tab card (`kite-switcher`) then taskbar
hover previews (`kite-peek`), Task view search and desktops, quick settings
narrower with bigger icons and no separator in split tiles, App Centre
Store-like layout, icon fixes (outline gears, three missing names).

Next: when those report, the full audit (`docs/desktop2-briefs/Z-audit.md`):
installed packages, end-to-end walk, regression inventory against 1.5.x,
six reviewers, fluid check, fix rounds. Known gaps for the audit: vivid
colours on Wayland (needs owner's yes: costs GPU per frame), desktop kept in
memory under pressure, XFCE-only keyboard layout not carried over. Rigs:
`kite2-rig` (live view, port 6081) and `kite2-iwan` (the owner's, 6096,
refresh on his word).

**2026-12-01 evening, paused at 88 % of the 5-hour window (checkpoint 16).**
This block is the current state; the older one below it is history.

Done by their agents (reports in the commit messages of checkpoints 9 to 15;
screenshots `tests/rig/out/<prefix>-*.png` are not in git):

| Package | State | Not verified |
|---|---|---|
| A shell, panel, taskbar, tray, clock, quick settings | done, plus a fix round (centred group, uniform buttons, reworked right end, tray overflow) | sign out; Wi-Fi "connected" icon; real services |
| B notifications, volume pop-up, media, Start in the shell, kite-screenshot | done | drag-to-arrange, arrow keys in Start |
| C lock, idle, greeter, session switch | done; lock re-checked in the main rig | battery, power buttons, Caps Lock hint, second monitor |
| D Settings, 13 pages | done | mostly against dbusmock; two screens; login background still talks to kite-login-theme (LightDM) |
| E icon theme, professional style, 269 icons | done; default icon theme | faint file-type signs at 16 px |
| F1 Files | done | drag and drop, USB, network shares |
| F2 Terminal, Text Editor, Image Viewer, Calculator, Screenshot | done | area screenshots, some menus |
| K kite-animate (compositor plug-in) | done; builds with `scripts/build-compositor.sh`; loaded in the main rig | menu fade; real speed |
| G Task Manager, App Centre, Drivers window on Wayland | **in progress, stopped at the limit** | everything |

`tests/shell` in the rig: 400 passed, 5 skipped (before G).

Still to do, in order (all by Opus sub-agents; the main session only
orchestrates, owner's instruction):
1. Finish G.
2. **H, XFCE out**: merge `origin/main` into this branch (it gained screen
   scale and sign-in with a finger or a face, built on XFCE and LightDM: port
   them), kite-shell replaces kite-desktop (`Conflicts`/`Replaces`/`Provides`,
   move wallpapers, avatars, the Brave wrapper, kite-accent, fonts and
   mimeapps over; delete the X11 files), ISO package lists without XFCE,
   LightDM out and greetd in (live hook with `initial_session`, Calamares'
   displaymanager), a postinst (icon cache, default session), the test suite
   (`tests/test-system.sh` checks many XFCE things), `tests/test-shell.sh`
   in `tests/run-all.sh`, kite-wayfire-plugins in `build.sh`, kite-update's
   replacement list, `kite-login-theme` writing `/etc/kite/login.conf`.
2b. **I, one look for every app** (owner, 2026-12-01: "all apps should look
   similar design"). Our own apps already share `kiteui`; this package covers
   the rest. GTK apps (Brave's dialogs, file pickers, polkit prompts, any GTK
   app from App Centre) follow Fluent with the accent: check them. **Qt apps**
   (VLC, the installer Calamares, ONLYOFFICE where it uses Qt dialogs) follow
   the same look through a Qt platform theme that takes GTK's colours and
   fonts (`qt5-gtk-platformtheme` / `qt6-gtk-platformtheme` or `qt5ct`/`qt6ct`
   with a palette written from the accent; pick the lightest that works,
   prove it with screenshots). Apps that draw their own frame (Brave, VS Code,
   ONLYOFFICE): set them to the light theme, system title bar or one that
   matches, Inter where they allow, our accent where they take one; record
   each setting and where it lives (policy file, skel default). Electron and
   Chromium apps get Wayland native flags where that is stable. Starts after
   H1 (it shares the package lists and kite-shell's control file).
3. **Integration pass**: the whole session in the main rig, every flow, the
   cross-package leftovers (two "Settings" entries in Start; a notification
   arriving over an open card; `hide_cards()` in notify; Escape in the tray
   overflow menu; `kiteui.pill_button` label setter; shortcuts unproven
   because `wtype` uses its own keymap: find a tool that sends real key codes).
4. **The audit** (section above), then fixes.
5. Rig image: bake in libgtk-session-lock0, python3-pampy and a built
   kite-animate (Dockerfile already lists the first two).

Owner's decisions so far that differ from Windows are listed in each agent's
report as "for the owner to veto"; none vetoed yet.

**Earlier: 2026-12-01 afternoon, first pause (about 85 % of the window).**
Pushed as checkpoint 2 on `v2.x`.

Done and seen working in the rig:
- The rig (`tests/rig`): Wayfire 0.9 headless with software OpenGL in Docker
  Desktop, noVNC, `rig-sync`, `rig-session`, `rig-env`, `rig-shot`, `rig-log`.
- The session: `kite-session` starts Wayfire with the built config; first
  login sets theme, icons and fonts in GSettings and `settings.ini`
  (`kite-shell-init`), apps come up in Fluent-Light with KiteOS icons.
- `kite-shell-config` (build / get / set / unset / keys) and `kite-wf`.
- Title bars: `preferred_decoration_mode = client`, so GTK apps draw Fluent's
  own title bar (seen on Mousepad and Thunar); the compositor's bar (dark,
  because Wayfire 0.9 writes titles in white) is only for apps without one.
- Accent colour: `kite-accent` has a Wayland path (wallpaper from
  desktop.json, theme switched through GSettings); seen switching to
  `KiteOS-Accent-A`.
- `kiteshell/wf.py` (IPC helper, event watch) and `kiteshell/gestures.py`
  (answered kite-gestures.service's swipes: up/down = Task view, sideways =
  earlier window; that service is gone since the compositor's plug-ins read
  the touchpad's swipes themselves, and gestures.py has the touch screen's
  edge swipes). `wf.views()` and the pick logic ran in the rig; the D-Bus
  side has not been exercised (it needs `kite-shell`, which does not exist).

**Not started: work packages A, B, C and D.** Four agents were started on
them and stopped about eight minutes later, before any of them had written a
file, when the limit came close. So there is no taskbar, no Start, no lock or
login screen and no Settings yet: the session shows a plain background with
app windows. To continue: start one agent per work package with the text
above plus the rules, then integrate (`kite-autostart` already starts
`kite-shell`, `kite-start --background` and `kite-idle` when they exist),
add `tests/test-shell.sh` to `tests/run-all.sh`, the `postinst`, the ISO
package list, and run the VM test.

To pick this up on another computer: `git fetch && git worktree add
../kite-os-wt/desktop2 v2.x` (on Windows add `-c
core.autocrlf=false` so the files keep Unix line endings), then
`bash tests/rig/rig.sh build && bash tests/rig/rig.sh up`, and in the
container `rig-sync && rig-session kite`; watch at
`http://127.0.0.1:6081/vnc.html?autoconnect=1&resize=scale`.

Found on the way:
- **Wayfire in Docker Desktop**: the WSL kernel's virtual GPU (vgem) is on the
  "faux" bus, which Debian 13's libdrm cannot identify, and dumb buffers are
  refused on render nodes. The rig points `renderD128` at the primary node
  (`tests/rig/in/entry`) and sets `WLR_RENDER_DRM_DEVICE=/dev/dri/card0`.
- Wayfire logs "The option command/..._binding_X is neither specified nor has
  a default value" for every command: harmless, stock configs do it too.
- **Open: title bars.** Wayfire 0.9's `decoration` draws white title text
  whatever the bar's colour, and no shadows. Light bars are unreadable. To
  decide: dark bars, client-side decorations (GTK draws Fluent's), or a
  decoration plug-in of our own.
- Touchpad gestures (three-finger swipe to Task view): done by the
  compositor's plug-ins (`kite-overview` and `vswipe`); kite-gestures is gone.
- **Open: accent colour** (kite-accent uses xfconf; needs a GSettings path),
  vivid colours (xrandr CTM has no Wayland equivalent in Wayfire 0.9),
  desktop-in-memory protection (kite-ui-protect names xfwm4 and picom).
- Nothing here has run on real hardware. Smoothness and battery use can only
  be judged on the Chromebook.

## Touch mode: the touch screen as a touchpad (2026-12-04)

On a computer with a touch screen (an input with `INPUT_PROP_DIRECT` that
reports finger positions; `kiteshell/tablet.py` `touch_screens`), quick
settings has a **Touchpad mode** tile; computers without one do not show it.
Off (the default) is today's behaviour: touches reach the apps as touches.
On, the whole screen works like a laptop touchpad:

- one finger slides: the pointer moves relative to where it is, faster for a
  quicker finger (a smoothstep gain, 0.9x for slow movements up to 2.9x for a
  flick; `speed` option);
- a quick tap: left click; two fingers tap: right click; three: middle click;
- two fingers slide: smooth scroll (direction and tap-to-click follow Mouse
  and touchpad settings, `[input] natural_scroll`, `tap_to_click`);
- tap, then touch again and slide: drag with the left button held (as
  libinput: the tap's press is held for 220 ms for a second touch; a tap
  that nothing follows is released then, so a tap-drag on a file is one
  press, not a double click).

A pen is not touched: it reaches the compositor as tablet events, not touch
events, and keeps working directly.

How it is wired. The choice is `touch_mode = touchscreen|touchpad` in
`~/.config/kite/shell.ini` `[kite-shell]` (`kiteshell/touchmode.py`, written
with `kite-shell-config set`). `kite-shell-config build` puts the compositor
plug-in `kite-touchpad` in Wayfire's plug-in list on a computer with a touch
screen and hands it the mode (`[kite-touchpad] mode`, see the long press below). The plug-in
(`compositor/kite-wayfire/src/kite-touchpad.cpp`, gestures in
`kite-touchpad-gesture.hpp`, checked by `tests/touchpad-gesture.cpp`) sets
`input_event_signal<wlr_touch_{down,motion,up}_event>::mode = IGNORE`
(Wayfire 0.9 `src/core/seat/touch.cpp`), so no client and none of Wayfire's
own touch gestures see the touch, and drives one virtual `wlr_pointer`
(`wlr_pointer_init`, announced on the backend's `new_input` as the
virtual-pointer protocol does in `core.cpp`) through its own motion, button,
axis and frame signals. Wayfire's cursor then does what it does for a mouse:
pointer focus with enter, leave and hover, bindings, implicit grabs, the
cursor back on screen. The virtual pointer also gives a touch-only computer
the seat's pointer capability, without which clients ignore pointer events.

Battery: without a touch screen the plug-in is not loaded. In touchpad mode: a few multiplications per touch event,
one 220 ms one-shot timer after a tap, nothing while the screen is untouched.
Measured: not on a device; the cost is arithmetic on events Wayfire already
handles.

Limits: touch positions are scaled by the size of the output the pointer is
on; Wayfire's edge swipes and three-finger touch gestures are off in touchpad
mode; Task view and the on-screen keyboard are then used with the pointer.
Only a real touch screen shows the feel (gain, slop and tap times are
constants in `touchpad_config_t`).

Quick settings is now 356 px wide (tiles 102 px, was 326 and 92) and the
switch in a detail page's head sits 22 px from the card's edge (was 16).

### Long press is a right click (touchscreen mode)

In Touchscreen mode (the default) a long press is a right click, as in
Windows: one finger held still (within 14 px) for 500 ms. A second finger,
a movement past 14 px or lifting early cancels it with no side effect, so a
title-bar drag (kite-decor hands a drag past its threshold to Wayfire's
move plug-in) and every other gesture are untouched.

The `kite-touchpad` plug-in is now loaded on every computer with a touch
screen (kite-shell-config uses the tile's detection, `touchmode.has_touch_screen`;
none without one) and gets the mode as `[kite-touchpad] mode`, read when the
first finger goes down. In touchscreen mode touches are not IGNOREd: they go
to the apps exactly as before. When the timer (one one-shot per touch-down,
cancelled by the second finger, movement or lift) runs out, the plug-in sends
`wlr_seat_touch_notify_cancel` to the app that has the finger (wlroots 0.18
`types/seat/wlr_seat_touch.c`: it sends `wl_touch.cancel` and drops that
client's touch points, so the rest of the touch reaches the app as nothing and
the lift cannot activate a button), warps the pointer to the finger, and
presses and releases the right button on the plug-in's virtual pointer.
Wayfire still gets the lift, so its own finger state and focus stay
consistent; the movement after the long press is IGNOREd. No growing-circle
hint is drawn: it would need a surface or render hook for every touch.

Battery: a few comparisons per touch event and one 500 ms one-shot timer per
touch; nothing while the screen is untouched.

Open: a long press that starts on a kite-decor title-bar button and is then
lifted there still reaches that button (decorations are scene nodes, not
clients, so the cancel does not reach them). Timing and slop are checked by
`tests/touchpad-gesture.cpp` (`longpress_t`); the feel needs a real touch
screen.

## Dragging a window by finger (2026-12-04)

Bug (Fujitsu Q7311): a finger drag on a title bar made the window jump to
where the mouse pointer last was. Cause: Wayfire 0.9's move plugin takes the
grab point of a client-requested move (`move_request`) from
`last_input_press_position`, which it stores in its raw touch-down listener
(`move.cpp`, `on_raw_touch_down`) through `get_global_input_coords()`. The raw
signal fires before the finger is registered (`touch.cpp`, `emit_device_event_signal`
precedes `finger_state.update`), so that function falls back to the hidden
mouse cursor. The window then moved by the offset between cursor and finger.

Fix (`kite-decor.cpp`, `on_raw_touch_down`): the decor listens to the same raw
touch-down signal and warps the hidden cursor under the first finger (layout
coordinates from the touch device's output, or the whole layout), so the move
plugin records the right grab point. `move_request` is unchanged, so edge snap,
workspace switch and maximised snap-off work with a finger. Order matters:
`wf::signal::provider_t` emits in connection order (`signal-provider.hpp`,
`push_back` and `for_each`), plugins are initialised in plugin-list order
(`plugin-loader.cpp`, stable sort by order hint) and kite-decor is listed before
`move`; a per-output plugin like move connects only once its output exists.
Compile- and unit-checked only; the feel needs the Fujitsu (no touch device in
the VM test bed).

## Dragging a tile to another desktop in Task view (2026-12-04; replaced 2026-12-22, see "Task view")

Owner: "in Task view, when I drag a window tile to another workspace, it moves
to that workspace." Drag a tile (mouse, touch or pen) and let it go on a
thumbnail in the strip: the window moves to that desktop, Task view stays open,
the tile fades out of this desktop's view and the target thumbnail is drawn
again. A drop anywhere else, or on the current desktop's own thumbnail, does
what it did before.

Mechanism (Wayfire 0.9.0): `scale` drags a tile with
`wf::move_drag::core_drag_t` (`plugins/scale/scale.cpp`: `drag_helper`,
`start_drag` in `handle_pointer_motion`, `handle_input_released`), obtained as
`wf::shared_data::ref_ptr_t<core_drag_t>`, so one instance is shared by every
plug-in that asks for it. `kite-scale-titles` asks for it and listens to
`drag_motion_signal` (position, in layout coordinates) and `drag_done_signal`
(`grab_position`, `focused_output`, `main_view`; `move-drag-interface.hpp`).
The GTK strip gets no pointer events while the compositor holds the drag, so
the decision is the compositor's.

- The shell publishes the thumbnails' rectangles over the existing Wayfire IPC
  (`kite-scale-titles/drop-zones`, in the output's own coordinates, with
  `output-id`), when Task view opens, whenever the strip is laid out again
  (60 ms debounce) and an empty list when it closes. The strip's corner is
  worked out from the output's `workarea` (`strip_origin`: the layer-shell
  surface is anchored to the bottom only, so it is centred in the work area with
  its bottom `STRIP_MARGIN` above it). `drop_zones()` builds the list.
- On `drag_done` the plug-in moves the window only if the tile had come away
  from its place (`!is_view_held_in_place()`, scale's 200 px snap-off), scale is
  on for that output and the point is inside a zone other than the current
  desktop: `wset->move_to_workspace(view, {desktop, y})`, with the view put in
  the same hide filter a desktop switch uses and `scale_update_signal` emitted,
  so scale lays the others out again and the tile fades. The window's children
  go with it (topmost parent). Otherwise scale's own handler runs as before.
- Highlight: `kite-scale-titles/drop-watch` (same watcher pattern as
  `kite-peek/watch`) sends `{"event":"drop-target","desktop":n|-1}` only when
  the desktop under a held tile changes; the card is drawn with an accent fill
  and ring. The shell opens the watch with Task view and closes it with it.
- The strip's pictures refresh from the view events the shell already watches
  (`view-workspace-changed`, `view-geometry-changed`); the click-through holes
  on the backdrop are recalculated after those too (`schedule_holes`).

Battery: nothing runs while Task view is closed; no timer in the plug-in. While
open: one IPC call per strip layout change and one event per change of the
desktop under a held tile.

Tests: `compositor/kite-wayfire/tests/drop-zones.cpp` (hit-testing, edges,
overlap, parsing and refusal of bad messages; `meson test`),
`tests/shell/test_taskview_logic.py` (`strip_origin`, `drop_zones`). The feel
and the strip's corner (it relies on the work area in `list-outputs`) are
checked in the VM: open Task view with two or more windows and two desktops,
drag a tile with the mouse onto another desktop's thumbnail (it should light up
while the tile is over it), let go; the window should be on that desktop, Task
view open and the tile gone. Also: a drop on the current thumbnail or on empty
space, a drag that never leaves the tile, Escape/close, then Task view again.

## App Centre reads the AppStream catalogue (2026-12-04)

Owner: App Centre listed packages that are not apps, and Home was a hand-written
list. App Centre (`kite-storage` 1.3.0) now uses Debian's DEP-11 catalogue
through the `AppStream` GObject bindings (`gi.require_version("AppStream",
"1.0")`, `AppStream.Pool`); `kite-storage` depends on `appstream` (which makes
apt fetch the catalogue on `apt update`), `apt-config-icons` (without it apt
fetches the catalogue but **no icons**, found on the device 2026-12-04) and
`gir1.2-appstream-1.0`.

- **Search**: `collect_search` asks `pool.search()` (ranked by AppStream), keeps
  components of kind `desktop-app` only, drops the packages in `HIDDEN_PACKAGES`,
  de-duplicates by package, then keeps what `apt-cache policy` says can be
  installed here (or is installed): up to `CATALOGUE_LIMIT` (40) rows with name,
  summary, categories and the catalogue's cached icon (`component_icon`: the
  cached file nearest to the size wanted, else the stock name). With no match,
  **Search all packages** runs the old `apt-cache search` (`collect_all_packages`).
- **Home**: `FEATURED` and `CATEGORIES` name each pick by component ID plus
  package: `(component ID, package, name, summary, icon)`. The catalogue gives
  the summary and icon (`shop_row`); the written ones are the fallback. Only picks
  apt has a candidate for are shown. Some Debian component IDs end in `.desktop`
  (`libreoffice-writer.desktop`): use the ID as the catalogue prints it.
- **Categories page** (sidebar, between Home and Installed): tiles for the ten
  freedesktop main categories in `CATEGORY_GROUPS` (friendly names), each with its
  app count; a tile opens the apps in it as a grid of the same tiles as Home, A to Z (`group_by_category`: an app with
  two main categories is in both), 60 first and **Show all** for the rest. The
  search field there (`filter_rows`: every word in name, summary or package) works
  on the groups already in memory, so it filters as you type. `collect_categories`
  loads every installable catalogue app once with one `apt-cache policy` call, when
  the page is first opened, and keeps it until App Centre closes. Without the
  catalogue the page says to run Updates > Check for updates. `--page categories`
  opens on it.
- **App page** (`open_page`, a modal dialog): description (`plain_text` turns the
  catalogue's small HTML into paragraphs), licence, download and installed size
  (`apt-cache show`, `parse_apt_show`) and up to three screenshots. The
  screenshots are fetched, one thread each, from the catalogue's own web
  addresses (`pick_screenshot_urls`: the thumbnail nearest 624 px) only when the
  page opens; nothing is cached or prefetched.
- **Fallback**: without the bindings, the catalogue or on a read error
  `appstream_pool()` returns `None` and every path above uses the old apt code,
  so App Centre works as before. `KITE_NO_APPSTREAM=1` forces that;
  `KITE_APPSTREAM_DIR=DIR` loads a catalogue folder instead of the system's
  (tests and try-outs). Installed (the `.desktop` + `dpkg-query -S` list) is
  unchanged. The parsing helpers still import without GTK.
- **Cost** (Debian trixie `InRelease`, 2026-12-04; only `main` publishes DEP-11,
  not updates, security or backports): per `apt update`, only when a file's hash
  changes, `Components-amd64.yml.xz` 5.2 MB plus (with `apt-config-icons`) the
  48 px (3.6 MB) and 64 px (7.4 MB) icon tarballs: 16.2 MB the first time
  (measured on the Fujitsu: 5.2 MB, then 11.0 MB). **Disk**, measured there: about
  47 MB: apt lists +18 MB (`/var/lib/apt/lists`), icons 19 MB
  (`/var/lib/swcatalog/icons`), catalogue cache 9.5 MB (`/var/cache/swcatalog`).
  The catalogue is 23.5 MB of YAML with 2,045 desktop apps. The release catalogue
  is dated 2025-08-08, so a stable system re-downloads little or nothing. **Battery**: no
  timer, daemon or polling; the pool loads once when App Centre first needs it
  (about 1 s to parse without the system cache, tens of milliseconds with it).

## Tab hover loop (2026-12-04, kite-shell 2.0.13)

A new Terminal window froze at 100 % of a core on the Fujitsu (1.25 scale), a
few seconds after opening, and held `org.kiteos.Terminal` so no other one could
start ("Failed to register: Timeout was reached"). `gdb -p` showed the main
thread in `gtk_main_do_event` and a tooltip label; faulthandler samples showed
`kiteui.py` `_enter` and `_show_close`. The title-bar tab (`TitleTab`) shows its
close button only under the pointer; the button changes the layout by a pixel,
the compositor reports a `leave-notify` although the pointer is still on the
tab, the handler hid the button, the tab came back under the pointer, and so on.
Now `_leave` asks where the pointer is (`get_pointer()`) and ignores the leave
while it is still on the tab (`kitetabs.pointer_inside`, tested); `_enter` does
nothing when the tab is already hovered. Files, Text Editor and Terminal share
the strip, so all three get the fix. Not reproduced in an isolated test (own
bus, nested `cage`), so the loop itself is inferred from the trace: check on
the device that a new Terminal stays idle (`top`) with the pointer resting on
its tab strip.
