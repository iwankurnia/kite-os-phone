# Audit 6: settings, XFCE and KiteOS 1.x against Kite Settings 2

Owner's question, 2026-12-02: "please compare xfce setting apps with kite, is
there any gap in feature?"

Read-only research, 2026-12-02, from the code on `v2.x`
(checkpoint 35, 6159e9d) and `main` (b155a74, KiteOS 1.5.16). Nothing was run:
every "Kite 2 has" is what the code does, not what was seen on screen. Where a
behaviour depends on the compositor or logind at run time it says "to check".

Sources:

- **Kite 2**: `packages/kite-shell/usr/lib/kite/shell/kitesettings/**` (16
  pages: network, bluetooth, display, graphics, sound, appearance, battery,
  keyboard, touchpad, datetime, users, signin, apps, drivers, firmware,
  about), `kiteshell/quick.py` (quick settings), `kiteshell/desktop.py`
  (desktop menu), `kiteshell/start.py` (power menu), `kiteshell/notify.py`,
  `kite-idle`, `share/kite/shell/wayfire.ini`, `autostart-skip`.
- **KiteOS 1.x**: `git show main:` of kite-desktop (`kite-power-settings`,
  `kite-login-settings`, `kite-fingerprint-settings`, `kite-face-settings`,
  `kite-graphics-settings`, `kite-firmware-settings`, `kite-scale`,
  `kite-layout`, `kite-vivid`, `kite-window-guard`, the xfconf defaults in
  `etc/skel` and `share/kite/layouts`), kite-system, kite-storage, the ISO
  package lists, `docs/HANDOFF.md`.
- **XFCE 4.20** as Debian 13 ships it: xfce4-settings (Appearance, Window
  Manager, Window Manager Tweaks, Workspaces, Desktop, Display, Keyboard,
  Mouse and Touchpad, Accessibility, Default Applications, MIME Type Editor,
  Removable Drives and Media, Colour Profiles, Settings Editor),
  xfce4-panel, xfce4-notifyd, xfce4-power-manager, xfce4-session,
  xfce4-screensaver, Thunar, plus the extra tools 1.x shipped
  (network-manager-applet, blueman, pavucontrol, system-config-printer).

## Short answer

Yes, there are gaps. Kite Settings 2 already covers more than 1.x did in most
areas a person uses every day, and it has things XFCE never had (power modes,
charge limit, sleep cost, graphics chips, firmware, drivers, sign-in
options). The gaps are mostly in the **parts XFCE got from other tools**,
and most of those tools are gone in desktop 2:

- **xfce4-power-manager** used to answer the power button, warn about a low
  battery, put an idle laptop to sleep and handle the lid with a screen
  attached. Desktop 2 has nothing in its place yet.
- **nm-applet** handled work Wi-Fi (802.1X), VPN and password prompts.
- **xfsettingsd** switched the built-in screen off when the lid closed with
  a monitor attached.
- **XFCE's Keyboard dialog** offered several layouts and your own shortcuts.

Counts (gap = partial or missing; "dropped on purpose" is not counted):

| Importance | Missing | Partial | Total gaps |
|---|---|---|---|
| must | 7 | 0 | **7** |
| should | 5 | 7 | **12** |
| nice | 29 | 13 | **42** |
| **All** | 41 | 20 | **61** |

Dropped on purpose: 13 rows. No gap: 52 rows.

Stop-gaps that are still on the ISO (desktop2's `kite-desktop.list.chroot` /
`kite-peripherals.list.chroot`): **nm-connection-editor** (from
network-manager-applet, which stays because mate-polkit needs it),
**pavucontrol** and **system-config-printer**. These are GTK 3 apps and should
run on Wayland. Their launchers have no `NoDisplay`, so they should show in
Start (to check). They cover part of several network, sound and printer gaps
until Settings has its own controls. **nm-applet itself is in
`autostart-skip`**, so no NetworkManager secret agent runs. A connection set
to "ask for the password every time" (VPN one-time codes, some 802.1X set-ups)
has nobody to ask.

Key to the importance column (a work laptop user): **must** = without it
work is lost, blocked or the battery is harmed; **should** = an everyday
office need or a clear regression from 1.x; **nice** = useful, rarely missed.

## The table

### Appearance

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| Style (GTK theme), dark mode | XFCE Appearance > Style (any theme); 1.x fixed Fluent-Light through kite-layout | Fluent-Light with the accent, fixed | dropped on purpose | nice | DESKTOP2: "Light only for now"; colours are written so a dark variant can follow |
| Icon theme | Appearance > Icons | Appearance > Icons drop-down (KiteOS, Papirus first) | none | nice | |
| Accent colour | 1.x kite-accent from the wallpaper | From the wallpaper, explained in a row; no manual choice | partial | nice | Windows offers both (audit 4, "could be better") |
| Font family (UI, monospace) | Appearance > Fonts | Nothing (Inter fixed) | missing | nice | GSettings `font-name`, `monospace-font-name`; GTK 3 on Wayland reads them |
| Antialiasing, hinting, subpixel order | Appearance > Fonts | Nothing | missing | nice | Owner tried other fonts and hinting on Ubuntu and went back to the defaults (memory "Ubuntu fonts and scaling"): low priority |
| Text size / DPI | Appearance > Fonts > custom DPI; 1.x `kite-scale` set the font DPI | Appearance > Text size (0.9 to 1.5, `text-scaling-factor`) | none | should | |
| Window scaling (1x / 2x) | Appearance > Settings > Window scaling (whole numbers, X11) | Display > Scale (1 to 2 in quarters, per screen) | none | should | Wayland: done better by the compositor (fractional, per screen) |
| Pointer size | Mouse > Theme > size; 1.x kite-scale | Appearance > Pointer size (24 to 64) | none | nice | |
| Pointer theme | Mouse > Theme | Nothing | missing | nice | Wayfire `[input] cursor_theme` + GSettings `cursor-theme` |
| Toolbar style, button images, menu images | Appearance > Settings | Nothing | dropped on purpose | nice | X11 / GTK 2-era options; one design for every app |

### Window manager and tweaks

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| Title-bar theme, title font, button layout | Window Manager > Style | Apps draw Fluent bars (client-side); kite-decor for the rest; Windows layout fixed | dropped on purpose | nice | Owner's checklist rules 1 to 3 fix the look |
| Focus model (click / follows mouse), click to raise | Window Manager > Focus | Click to focus and raise, fixed | missing | nice | Wayfire's `follow-focus` plug-in could give "focus follows mouse" |
| Snapping to edges and quarters | Window Manager > Advanced, Tweaks | On (`[move] enable_snap`, quarter snap); no switch | none | should | |
| Double-click on the title bar | Window Manager > Advanced | Maximise (GTK's own bars, kite-decor) | none | nice | |
| Compositor (shadows, opacity, vsync) | Tweaks > Compositor; 1.x picom | kite-decor and kite-animate, fixed | dropped on purpose | nice | Wayland: the compositor always syncs; there is no "off" |
| Reduce motion (no animations) | 1.x `ANIMATIONS=0` for picom (HANDOFF) | `kite-animate` has `reduce_motion`, but Settings has no switch | partial | nice | One switch in Appearance or an Accessibility section, S |
| Placement of new windows | Tweaks > Placement | Centred, never off screen (kite-place), fixed | none | nice | |
| Cycling windows (Alt+Tab options) | Tweaks > Cycling | kite-switcher, fixed | none | nice | |
| Super+drag move / resize | Tweaks > Accessibility | Super+left drag moves, Super+right drag resizes | none | nice | |

### Workspaces (desktops)

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| Number of desktops | Workspaces > count; 1.x used one | Task view: add and close desktops, Ctrl+Super+D / F4 / arrows | none | nice | |
| Desktop names | Workspaces > names | No names | missing | nice | Windows 11 lets you rename them in Task view |
| Margins | Workspaces > Margins | Nothing | dropped on purpose | nice | X11 tweak; layer-shell exclusive zones do the job |

### Desktop

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| Wallpaper | Desktop > Background | Appearance > Wallpaper (KiteOS pictures + your own); desktop menu "Next desktop background"; accent follows | none | should | |
| Wallpaper per monitor or per desktop | Desktop > Background (per monitor, per workspace) | One picture for every screen | missing | nice | |
| Wallpaper style (fill, fit, centre, tile, plain colour) | Desktop > Background > Style | Cover only | missing | nice | |
| Wallpaper slideshow | Desktop > Background > change every N | A menu item for the next picture; no timer | partial | nice | A timer costs a wake-up: keep it off in Battery saver |
| Desktop icons and menu | Desktop > Icons, Menus; 1.x showed no icons | Icons, sizes, auto-arrange, sort, Personalise, Display settings, Open in Terminal (right-click) | none | nice | Better than 1.x |

### Panel (taskbar)

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| Position, size, plug-ins | Panel preferences; 1.x fixed by kite-layout | Bottom, 40 px, fixed | dropped on purpose | nice | Windows-like bar by design |
| Autohide | Panel > Display | Nothing | missing | nice | Windows has it; useful at 1366 x 768 |
| Alignment | 1.x fixed (centred) | Appearance > Taskbar alignment (Centre, Left) | none | nice | |
| Pinned apps | Docklike plug-in pins | Right-click Pin / Unpin; `taskbar.json` | none | should | |
| Clock format | Clock plug-in format | Date and time > 24-hour clock | none | nice | No seconds or custom format; Windows has neither |

### Display

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| Resolution, refresh rate, rotation, scale | Display > General | Display page per screen, keep-or-revert dialog | none | must | Done by `wlr-randr` + `kite-shell-config set output:NAME` |
| Extend left / right, mirror | Display > position, mirror | "Second screen": On the left, On the right, Same picture | none | must | |
| **Second screen only / switch a screen off** (Windows' Win+P) | Display: each output on/off; Super+P quick chooser (`xfce4-display-settings --minimal`) | Not offered: `ARRANGEMENTS` has left, right and mirror only | missing | **must** | `pages/display.py:27`. For a projector or a laptop on a dock |
| **Lid closed with a monitor attached** | xfsettingsd switched the built-in panel off on lid close, back on when it opened | logind `HandleLidSwitchDocked=ignore`; nothing in the shell watches the lid, so the closed built-in screen stays part of the desktop (windows and the taskbar can land on it) | missing | **must** | `kiteshell/*` has no lid code; to check on hardware |
| Primary screen (where the taskbar sits) | Display > Primary; panel output choice | Always the first monitor (`panel.py:1`) | missing | should | Needs the lid fix too, or the bar can sit on the closed screen |
| Above / below, three or more screens | Display drag-and-drop layout | Left / right only; "Only the first two screens are arranged here" | partial | nice | |
| Profiles per set of monitors | Display > Profiles, auto-applied (4.20) | Choices saved per output name in `shell.ini`, so a known monitor gets its mode back | partial | nice | to check: position after re-plugging |
| Night light | Not in XFCE 4.20 or 1.x | Nothing | missing | nice | New, Windows has it. Wayfire on wlroots should expose gamma control; `wlsunset` is in Debian (to check) |
| Vivid colours | 1.x `kite-vivid` (xrandr CTM) | Nothing | dropped on purpose | nice | Known gap in DESKTOP2: no CTM in Wayfire 0.9, a shader costs GPU every frame, needs the owner's yes |
| 60 Hz in Battery saver | 1.x `kite-refresh` | Display > "Lower refresh rate in Battery saver" (only with a fast panel) | none | nice | |
| Screen scale suggestion | 1.x `kite-scale auto` | Display > Scale marks the suggested step | none | should | |
| Colour profiles (ICC) | Colour Profiles (colord) | Nothing | dropped on purpose | nice | Wayland: Wayfire 0.9 has no colour management, so not possible now |

### Keyboard

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| Repeat delay and speed | Keyboard > Behaviour | Keyboard > Typing, with a test field | none | nice | |
| One layout + variant | Keyboard > Layout | Keyboard > Layout (search list) + Variant; first login takes `/etc/default/keyboard` | none | must | Known gap in DESKTOP2: a 1.x account's own XFCE layout is not carried over |
| Several layouts and a switch key | Keyboard > Layout (list, switch combination); layout plug-in | Settings writes one layout. The panel already shows a layout button when `xkb_layout` has more than one | partial | should | Write `xkb_layout = us,id` + `xkb_options = grp:...`; S to M |
| Keyboard options (Caps Lock, Compose) | Keyboard > Layout > options | Nothing | missing | nice | Wayfire `xkb_options`; Chromebook keys come from keyd |
| Num Lock at start | Keyboard > Behaviour | Nothing | missing | nice | |
| Your own shortcuts (open an app, run a command) | Keyboard > Application Shortcuts (add, edit, remove) | Read-only list of the built-in shortcuts | partial | should | `kite-shell-config set command binding_X / command_X` already works from a terminal |
| Window keys (Chromebook / standard) | 1.x `kite-layout keys` | Keyboard > Window keys (Automatic, Chromebook, Standard) | none | should | |

### Mouse and touchpad

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| Pointer speed (mouse, touchpad) | Mouse and Touchpad > Buttons and Feedback | Two sliders | none | should | |
| Acceleration profile (flat / adaptive) | Mouse and Touchpad (libinput profile) | Nothing | missing | nice | Wayfire `mouse_accel_profile`, `touchpad_accel_profile` |
| Tap to click, natural scrolling, pause while typing, left-handed | Mouse and Touchpad; 1.x `50-kite-touchpad.conf` | All four | none | should | |
| Scroll method (two fingers / edge), click method (areas / fingers), middle-click emulation | Mouse and Touchpad > Touchpad | Nothing (libinput defaults) | missing | nice | Wayfire `scroll_method`, `click_method`, `middle_emulation`; S |
| Touchpad off, or off while a mouse is plugged in | Mouse and Touchpad > device on/off | Nothing | missing | nice | Wayfire `disable_touchpad_while_mouse` |
| Double-click speed, drag threshold | Mouse and Touchpad > Behaviour | Nothing | missing | nice | |

### Accessibility

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| Larger text and pointer | Appearance, Mouse | Appearance > Text size, Pointer size | none | should | No Accessibility page yet; search finds them |
| Sticky, slow and bounce keys, mouse keys | Accessibility (XKB AccessX) | Nothing | missing | nice | Wayland: wlroots/Wayfire 0.9 has no AccessX, so this needs a plug-in |
| Screen magnifier | xfwm4 zoom (Alt + mouse wheel), on by default in 1.x | Nothing | missing | nice | Load Wayfire's `zoom` plug-in (Super + wheel): S |
| High contrast | A high-contrast style | Nothing | missing | nice | |
| Screen reader | Accessibility > assistive technologies (Orca was not shipped) | Nothing | none | nice | Neither had Orca |

### Notifications

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| Do not disturb | Notifications > Do not disturb | Quick settings tile (`app.do-not-disturb`, remembered) | none | should | |
| Log / history | Notifications > Log | History of 50 above the calendar | none | should | |
| Turn off notifications per app | Notifications > Applications | Nothing, and no Notifications page | missing | should | Shell side: `notify.py` would drop a muted app's cards into the history; S to M |
| Position, duration, look | Notifications > General; 1.x bottom right, 6 s | Bottom right, 5 s, fixed | dropped on purpose | nice | As Windows 11 |

### Power (xfce4-power-manager, screensaver, KiteOS power)

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| Power modes | 1.x `kite-power-settings` slider | Battery > Power mode + quick-settings tile | none | must | |
| Battery level and time left | Power manager plug-in | Battery page, quick settings | none | must | |
| Charge limit about 80 % | 1.x `kite-power-settings` | Battery > "Stop charging at about 80 %" (where offered) | none | should | |
| Cost of a night asleep | 1.x | Battery > "Asleep with the lid closed" | none | nice | |
| Screen off after | xfpm DPMS: on battery 6 min, plugged in 11 min | One "Switch the screen off after" choice | partial | nice | No separate battery / plugged-in times |
| Lock after | xfce4-screensaver 8 min, lock before sleep | Battery > "Lock the screen after"; `kite-idle` locks before sleep | none | must | |
| **Sleep when idle** | xfpm: hibernate after 30 min idle on battery | Nothing: `kite-idle` only locks, Wayfire only switches the screen off | missing | **must** | Battery first: a laptop left open on a desk drains overnight |
| **Power button** | xfpm took the button and asked (`power-button-action` 3) | Nothing takes it: no logind `HandlePowerKey` drop-in and no inhibitor, so logind's default **powers off at once** | missing | **must** | Unsaved work lost. On the Chromebook the power key is on the keyboard's top row |
| **Low battery warning** | xfpm notification at the warning level | Nothing (no code in `kiteshell` or `kitesettings`) | missing | **must** | The quick-settings `Status` already listens to UPower all the time: no extra wake-up |
| Critical battery action | UPower, `CriticalPowerAction=Hibernate` from kite-hibernate-setup | Same (system, no UI) | none | should | |
| When I close the lid | xfpm lid options; 1.x logind suspend / suspend-then-hibernate | Fixed by kite-system / kite-hibernate-setup; no choice | partial | should | Windows has "When I close the lid"; audit 4 also asks for it |
| Dim the screen when idle on battery | xfpm: after 120 s to 30 % | Nothing | missing | nice | Wayfire 0.9 has no dimming; needs a step before `dpms_timeout` |
| Hibernate in the power menus | Log-out dialog (`ShowHibernate`) | Start's power menu has it; quick settings' does not | partial | nice | |
| Brightness slider and keys | xfpm keys, panel plug-in | Quick settings slider, keys and pop-up | none | must | |

### Session and start-up

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| Start-up apps on / off | Session and Startup > Application Autostart | Apps > Start-up apps (switches); Task Manager | none | should | |
| Add your own start-up command | Session and Startup > Add | Nothing | partial | nice | |
| Saved sessions | Session and Startup > Session (1.x `SaveOnExit=false`) | Nothing | dropped on purpose | nice | Wayland has no session saving |
| Confirm on sign-out | `PromptOnLogout=true` | Sign out acts at once | dropped on purpose | nice | As Windows 11 |

### Apps, files and drives

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| Default apps | Default Applications | Apps > Default apps (web, email, files, text, images, video, music) | none | should | No terminal choice (nice) |
| One file type → one app | MIME Type Editor | Files' "Open with" can make an app the default | partial | nice | No list of every type |
| File manager preferences | Thunar preferences | Files' own menu (hidden files, view) | partial | nice | See audit 4 (Files findings) |
| Removable drives | Removable Drives and Media (mount, open, autorun, camera import, audio CD) | Apps > Drives: mount automatically, show the files | partial | nice | No autorun or photo import |
| App finder, menu | xfce4-appfinder | Start search, pins, folders | none | nice | |
| Settings editor | xfconf Settings Editor | `kite-shell-config get/set` in a terminal | dropped on purpose | nice | Not needed for users |

### Network (nm-applet, nm-connection-editor)

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| Wi-Fi on / off, networks, connect (open, WEP, WPA-PSK, WPA3), forget | nm-applet | Network page + quick-settings chooser | none | must | |
| Wired status and details | nm-applet | Network > Wired, Connection details (read only) | none | should | |
| **Work Wi-Fi: WPA2/3-Enterprise (802.1X: PEAP, TTLS, certificates)** | nm-applet's dialog | Refused: "needs a sign-in with a user name ... Settings cannot set that up yet" (`pages/network.py:409`) | missing | **must** | Stop-gap: nm-connection-editor, but no secret agent asks for a password that is not stored |
| **VPN (WireGuard, OpenVPN; on / off; import)** | nm-applet menu + nm-connection-editor | Nothing | missing | **must** | No VPN plug-in package in either ISO (1.x could do WireGuard natively). Needs a secret agent for one-time codes |
| Hidden network | nm-applet "Connect to hidden network" | Nothing | missing | should | Audit 4 A4-13 |
| Fixed IP address, DNS, proxy | nm-connection-editor | Read-only details | partial | should | nm-connection-editor still installed |
| Hotspot | nm-connection-editor | Nothing | missing | nice | |
| Flight mode | nm-applet (networking on / off) | Wi-Fi and Bluetooth tiles only | missing | nice | Audit 4 A4-13 asks for it too |
| Metered connection | nm-connection-editor | Nothing | missing | nice | |

### Bluetooth (blueman)

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| On / off, pair, connect, disconnect, forget | blueman | Bluetooth page (visible while open, agent for codes) + quick-settings chooser | none | must | |
| Send and receive files | blueman (OBEX) | Nothing | missing | nice | |
| Headset audio mode (A2DP / HFP) | blueman, pavucontrol | WirePlumber switches by itself when the microphone is used | partial | nice | pavucontrol still installed |
| Rename this computer | blueman adapters | Nothing | missing | nice | |

### Sound (pavucontrol, panel plug-in)

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| Output and input device, volume, mute | pulseaudio plug-in, pavucontrol | Sound page + quick-settings slider and chooser | none | must | Audit 4 A4-1 / A4-2 (long and non-ASCII names) are bugs, not gaps |
| Volume per app | pavucontrol > Playback | Nothing | partial | should | pavucontrol still installed |
| Microphone level meter / test | pavucontrol > Input Devices | Nothing | missing | should | For video calls |
| Card profiles (HDMI, analogue, headset) | pavucontrol > Configuration | Nothing | partial | nice | pavucontrol still installed |
| Balance | pavucontrol | Nothing | missing | nice | |

### Accounts and sign-in

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| Your picture, login background | 1.x `kite-login-settings` | Your account page | none | should | |
| Fingerprint, face | 1.x `kite-fingerprint-settings`, `kite-face-settings` | Sign-in options | none | should | |
| Change your password | Neither (terminal `passwd`) | Nothing | missing | should | Audit 4 A4-12 |
| Add or remove accounts, sign in automatically | Neither | Nothing | missing | nice | Windows has them |

### Date, time, language

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| Automatic time, time zone, manual time, 24-hour | Clock plug-in (format only) | Date and time page (timedated) | none | should | Better than 1.x |
| Date formats, first day of the week | Neither | Nothing | missing | nice | |
| Language and region | Neither (Calamares sets the locale) | Nothing | missing | nice | |

### Printers and scanners

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| Printers | system-config-printer | No page; system-config-printer still installed | partial | should | CUPS finds IPP Everywhere printers by itself |
| Scanners | Document Scanner (simple-scan) | Same app | none | nice | |

### System and KiteOS's own tools

| Area | XFCE / KiteOS 1.x had | Kite 2 has | Gap | Importance | Note |
|---|---|---|---|---|---|
| Graphics chips, NVIDIA driver, Secure Boot key | 1.x `kite-graphics-settings` | Graphics page | none | should | |
| Drivers | `kite-drivers` window | Drivers page | none | should | |
| Firmware updates | 1.x `kite-firmware-settings` | Firmware page | none | should | |
| KiteOS updates | `kite-update` (terminal), App Centre | About > Check for updates opens a terminal | partial | should | Audit 4 A4-11: open App Centre's Updates |
| App Centre, apps on an external disk | kite-app-centre, kite-storage | Same app | none | should | |
| About this computer | Neither | About page | none | nice | |
| Keeping the desktop in memory under pressure | `kite-window-guard`, `kite-ui-protect` | Nothing | dropped on purpose | nice | Known gap in DESKTOP2 (names xfwm4 and picom); not a setting |
| Put the desktop back to the KiteOS default | `kite-layout desktop` | Nothing | missing | nice | |
| Hibernation set-up | `sudo kite-hibernate-setup` | Same | none | nice | |

## Must-have gaps, in priority order

1. **Power button powers off at once.** Ask instead, as 1.x did. The shell
   (`kiteshell/quick.py` `Status`, always running) takes logind's
   `handle-power-key` inhibitor and opens the power menu (or a
   Sleep / Restart / Shut down card). A kite-system drop-in
   `HandlePowerKey=suspend` covers the case where the shell is not running.
   Add a Battery-page row "When I press the power button" (`pages/battery.py`,
   `power.py`). **S**.
2. **No low-battery warning.** A notification at UPower's `WarningLevel`
   (low, then critical: "the computer will hibernate"), sent from the same
   `Status` object that already watches the DisplayDevice. It needs no
   Settings page; an optional "Warn me at" row could go on Battery later.
   **S**.
3. **No work Wi-Fi (802.1X).** In `pages/network.py`: an Enterprise dialog
   with PEAP / TTLS, identity, password, a CA certificate or a "don't check"
   warning, and the domain; plus `net.py` support. Certificate-based TLS can
   wait. Also give the shell (or Settings) a NetworkManager secret agent,
   which `autostart-skip` removed together with nm-applet. **M** (L with TLS
   certificates).
4. **No VPN.** A VPN section in `pages/network.py`: list NM's `vpn` and
   `wireguard` connections with on / off; "Import a file" (`.conf` /
   `.ovpn` through NM's import); show the VPN in quick settings and the
   network icon. Decide which plug-in packages go on the ISO
   (`network-manager-openvpn` at least). Needs the same secret agent as 3.
   **L**.
5. **Laptop on a dock: lid closed, or a projector.**
   - (a) "Second screen only" and "This screen only" next to left, right and
     mirror (`ARRANGEMENTS` in `pages/display.py`, `randr.arrange`). **S**.
   - (b) The shell watches UPower's `LidIsClosed`: with another screen on, it
     switches the built-in one off through `kite-shell-config set output:NAME
     mode off`, and back on when the lid opens. The taskbar then moves to the
     screen that is left (`panel.py`). A new small `kiteshell` module, no
     timer. **M**.
   - The "Primary screen" should gap fits here as a third step.
6. **No sleep when idle.** A Battery-page row "Put the computer to sleep
   after" (on battery: 30 min by default, as 1.x; plugged in: never), written
   to `~/.config/kite/idle.conf`. `kite-idle` adds a swayidle `timeout ...
   systemctl suspend-then-hibernate` (or `suspend` when hibernation is not
   set up). Wayfire's idle-inhibit keeps a playing video awake (to check).
   **S**.

The should list after these, in the same spirit: change password
(`pages/users.py`, S), hidden network + fixed IP / DNS
(`pages/network.py`, M), per-app volume and a microphone meter
(`pages/sound.py`, M), several keyboard layouts with a switch key
(`pages/keyboard.py` + `xkb.py`, S to M), your own shortcuts
(`pages/keyboard.py`, M), notifications page with per-app off (new
`pages/notifications.py` + `notify.py`, M), lid action choice
(`pages/battery.py`, S), primary screen (`pages/display.py` + `panel.py`, S),
printers page (new `pages/printers.py` listing CUPS queues, "Add a printer"
opening system-config-printer, M), and About's update button opening App Centre
(`pages/about.py`, S).
