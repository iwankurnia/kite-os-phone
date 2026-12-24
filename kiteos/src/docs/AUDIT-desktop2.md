# Audit of KiteOS desktop 2: outcome

Branch `v2.x`, 2026-12-02. This is the closing record of the full
audit (`docs/desktop2-briefs/Z-audit.md`): what the six reviewers found, what
the fix rounds did about it, and what is left. The reviewers' own reports stay
in `docs/audit/1-install-e2e-regressions.md` to `6-settings-gap.md`; finding
ids (A1-* to A5-*, G-*) are theirs.

The audit was read at checkpoint 34 (`ed7b089`) and this record written at
checkpoint 43 (`34a0cc3`). **Brought up to date on 2026-12-02** after
checkpoints 44 to 46 (`fea4fdb`, `6086a66`, `d666d36`: Task view by keyboard,
KiteOS's own polkit agent, flight mode, reset desktop, auto-hide, accent
presets, night light, accessibility, hotspot, Bluetooth files, balance,
accounts, Region page, clock date order) and the owner's decisions of that
day (OpenVPN, Bluetooth file transfer and the white pointer on the ISO,
weeks from Sunday with mdy dates, title-bar tabs everywhere).

**How "fixed" was decided.** Mostly from the fix rounds' own reports. A sample
of claims was checked against the code with grep; those say "(checked)" in
the last column. A finding marked fixed without "(checked)" is the round's
word only. Nothing here was run on a screen or on hardware: these passes read
code and reports, they did not rebuild or re-walk the audit.

## 1. Summary

Findings by area, severity and status (reviewer 6's gap table is counted
separately, below).

| Area | Findings | Blocker | Should | Nice | Not verified | Fixed | Partly | Open | Owner decision | On purpose | Needs hardware |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A1 Install, end-to-end, regressions | 33 | 9 | 13 | 10 | 1 | 28 | 2 | 2 | 0 | 0 | 1 |
| A2 Shell | 30 | 3 | 13 | 14 | 0 | 30 | 0 | 0 | 0 | 0 | 0 |
| A3 Windows and fluid | 23 | 3 | 14 | 6 | 0 | 18 | 2 | 1 | 2 | 0 | 0 |
| A4 Settings and apps | 39 | 2 | 20 | 17 | 0 | 35 | 1 | 0 | 1 | 1 | 1 |
| A5 Lock, login, one design | 30 | 1 | 19 | 10 | 0 | 27 | 0 | 2 | 1 | 0 | 0 |
| **All A-findings** | **155** | 18 | 79 | 57 | 1 | 138 | 5 | 5 | 4 | 1 | 2 |
Nothing was dropped between the reports and the table: every id above is in
section 2. Reading the totals:

- **All 18 blockers are fixed** (A1-5 and A1-10, partly at checkpoint 43, are
  done: separate screen-off times; Reset desktop, reduce motion, Bluetooth
  send-file, Super+R).
- **74 of 79 "should" findings are fixed.** The other five: two wait on
  owner calls (A3-16 title alignment; A4-17 / A5-14 tabs, decided on
  2026-12-02 and being built), two are partly (A3-6 Task view spacing with
  40 windows, A3-17 an oversize window opened unfitted once), none is open.
- **What is left is "nice"**: 5 open (A1-32, A1-33, A3-23, A5-25, A5-28) and
  3 partly (A1-22, A1-28 / A4-26).

Reviewer 6's settings-gap table (61 gaps against XFCE and 1.x):

| Importance | Gaps at the audit | Now fixed | Partly | Open |
|---|---|---|---|---|
| must | 7 | 7 | 0 | 0 |
| should | 12 | 12 | 0 | 0 |
| nice | 42 | about 30 | not counted | about 12 |

The nice-gap counts are approximate: those rows have no ids, and they were
checked by grepping the Settings pages, not one by one on screen. Built
since the audit: manual accent (presets), interface font, pointer theme,
focus follows the mouse, reduce motion, wallpaper per screen, fit and
slideshow, taskbar auto-hide, night light, touchpad scroll and click methods
and "off with a mouse", acceleration profile, magnifier, high contrast,
separate screen-off times, dimming on battery, hotspot, flight mode, metered
connection, Bluetooth file transfer and the computer's Bluetooth name, card
profiles, balance, adding and removing accounts, date formats and the first
day of the week, language and region, keyboard options, Reset the desktop.
Still open: Num Lock at start, desktop names, three or more screens
arranged, double-click speed, a list of every file type, antialiasing and
hinting, Hibernate in the quick-settings power menu; sticky, slow and bounce
keys cannot be done on Wayfire 0.9 (no AccessX; the Accessibility page says
so).

## 2. Every finding

Status key: **fixed**; **partly**; **open**; **owner decision** (code is not
the blocker, he must choose); **on purpose** (left as it is deliberately);
**needs hardware** (cannot be settled in the rig). Severity is the
reviewer's. A finding that two reviewers made (for example A1-7 and A5-9) is
listed under both ids.

| Id | Title | Severity | Status | Where / note |
|---|---|---|---|---|
| A1-1 | Date and time cannot change time zone (timedated on demand) | blocker | fixed | datetime.py; unverified on a real install |
| A1-2 | Shell vanished, nothing restarted it | blocker | fixed | kite-shell-guard, shell log |
| A1-3 | Power button powers off at once | blocker | fixed | kiteshell/power.py (inhibitor + KEY_POWER) |
| A1-4 | No hibernate after 30 min idle on battery | blocker | fixed | kite-idle-sleep, idlepolicy.py |
| A1-5 | No dimming on battery; one screen-off time | blocker | fixed | dim (kite-idle) and separate screen-off times on battery and mains (idle.conf SCREEN_OFF_ON_BATTERY / SCREEN_OFF_PLUGGED_IN, Battery page, power.py) (checked 2026-12-02) |
| A1-6 | earlyoom may kill wayfire or the shell | blocker | fixed | earlyoom.service.d/kite.conf (checked) |
| A1-7 | Accent not taken from the wallpaper at login | blocker | fixed | kite-shell-init (checked) |
| A1-8 | No shadow on compositor title bars | blocker | fixed | kite-decor (compositor round; not re-checked) |
| A1-10 | Gone: Reset desktop, animation opt-outs, blueman send-file, Ctrl+Shift+W, Super+R | blocker | fixed | all five back: Reset desktop (Appearance, kite-shell-config reset-desktop), reduce motion (Appearance, Accessibility), send-file (Bluetooth > Files, obex.py; bluez-obexd on the ISO 2026-12-02), Ctrl+Shift+W, Super+R (wayfire.ini binding_run) (checked 2026-12-02) |
| A1-9 | Drivers launcher has OnlyShowIn=XFCE | should | fixed | kite-drivers.desktop OnlyShowIn=XFCE;KiteOS; and kite-session sets XDG_CURRENT_DESKTOP=KiteOS (checked 2026-12-02) |
| A1-11 | Two entries named Settings in Start | should | fixed | start.py |
| A1-12 | Three different default account pictures | should | fixed | shared avatar (Settings gap build) |
| A1-13 | Date and time shows 12-hour time with 24-hour on | should | fixed | datetime.py |
| A1-14 | Tray tooltip covers open quick settings | should | fixed | panel.py, quick.py |
| A1-15 | About: Debian name and version, no KiteOS logo | should | fixed | about.py |
| A1-16 | Start-up apps lists system plumbing | should | fixed | apps.py |
| A1-17 | Power menu offers Hibernate under Secure Boot | should | fixed | start.py |
| A1-18 | Images has no empty state | should | fixed | kite-images |
| A1-19 | Task view search shows the last match | should | fixed | taskview.py |
| A1-20 | Polkit prompt is MATE's (title, wording, icon) | should | fixed | KiteOS's own agent in the shell, kiteshell/polkitagent.py (checkpoint 44, checked) |
| A1-21 | Always-resident Xwayland, polkit agent, printer applet | should | fixed | shell round; memory saving not measured |
| A1-27 | USING.md out of date | should | fixed | system gap build |
| A1-22 | Greeter user gets a full audio session | nice | partly | lock/login round |
| A1-23 | Pop-up stays open over a new window | nice | fixed | popup.py |
| A1-24 | Volume slider gone after sound server restart | nice | fixed | media.py |
| A1-25 | Screenshot notification has no action | nice | fixed | kite-screenshot: the saved picture's notification has actions (checked 2026-12-02) |
| A1-26 | Drivers page repeats itself | nice | fixed | drivers.py |
| A1-28 | Files clash dialog wording | nice | partly | apps round |
| A1-29 | Desktop menu has no Paste | nice | fixed | desktop.py |
| A1-30 | Wrong 'go back to x11' hint | nice | fixed | lock/login round |
| A1-32 | Resource report still says XFCE, Xorg, lightdm | nice | open | kite-resource-report:40-42 (checked) |
| A1-33 | Transitional kite-desktop vanishes on upgrade | nice | open | harmless; left |
| A1-31 | Brave Wayland flags, hardware decode, web-app buttons | not verified | needs hardware | check brave://gpu on the device |
| A2-1 | Taskbar overflow pushes tray and clock off screen | blocker | fixed | panel.py, taskbar.py ("…" overflow) |
| A2-2 | Notification pop-up covers open quick settings | blocker | fixed | notify.py (suppressed flag, checked) |
| A2-3 | Shell died, nothing restarted it (double destroy) | blocker | fixed | kite-shell-guard + notify.py |
| A2-4 | No keyboard focus ring in pop-ups | should | fixed | shell.css |
| A2-5 | Super tap, Super+A, Super+N missing | should | fixed | wayfire.ini binding_start_tap (checked) |
| A2-6 | Cut-off text has no tooltip | should | fixed | start.py, quick.py, clock.py |
| A2-7 | Notification in the centre cannot be clicked or read | should | fixed | clock.py (invoke, checked) |
| A2-8 | Long app name widens notification cards | should | fixed | notify.py |
| A2-9 | No CJK font on the ISO | should | fixed | fonts-wqy-microhei (checked) |
| A2-10 | Desktop icon labels hard to read | should | fixed | desktop.py |
| A2-11 | Start hides ordinary apps in System | should | fixed | start.py classify() |
| A2-12 | Two Settings in Start | should | fixed | start.py |
| A2-13 | Quick-settings tile labels cut at 11 characters | should | fixed | quick.py (limit gone, checked; in no round report) |
| A2-14 | Hover previews run off screen with many windows | should | fixed | kite-peek (compositor 0.5.0) |
| A2-15 | Tray menu gutter and square corners | should | fixed | tray.py (checked) |
| A2-16 | Clock mixes fixed date names with locale calendar | should | fixed | owner: `kite-shell date_order` (Settings > Region) for the order, the language's names (LC_TIME), weeks from Sunday with mdy (checkpoint 46 + 2026-12-02, checked) |
| A2-17 | No Airplane mode tile | nice | fixed | quick.py Flight mode tile, kiteshell/flight.py (checkpoint 44, checked) |
| A2-18 | Wi-Fi errors all 'Could not connect' | nice | fixed | quick.py wifi_failure_text (reasons, checked) |
| A2-19 | Bluetooth devices without icon get a phone | nice | fixed | quick.py (fallback checked; in no round report) |
| A2-20 | Burst of notifications trickles for a minute | nice | fixed | notify.py BURST: one summary card per app (checked) |
| A2-21 | Notification centre not grouped by app | nice | fixed | clock.py group_notes (checked) |
| A2-22 | Start search not in natural order | nice | fixed | start.py natural_key (checked) |
| A2-23 | Tooltips dark and very wide | nice | fixed | light style (A5-21) and tips.wrap at 56 characters (checked) |
| A2-24 | Filled glyph in the desktop menu | nice | fixed | desktop.py (as A5-19) |
| A2-25 | Taskbar right-click menu differs from desktop's | nice | fixed | taskbar.py |
| A2-26 | No per-app volume | nice | fixed | Settings sound page (not in the quick-settings card) |
| A2-27 | Today loses its mark when another day is clicked | nice | fixed | clock.py: today an accent circle, the picked day a ring (checked) |
| A2-28 | Right-to-left notifications aligned left | nice | fixed | notify.py text_xalign, used by the toasts and the centre (checked) |
| A2-29 | (null) as a sound output's name | nice | fixed | quick.py parse_sinks |
| A2-30 | Stale comment in shell.css | nice | fixed | shell.css header comment rewritten (checked) |
| A3-1 | Hover pop-up eats clicks on the taskbar | blocker | fixed | kite-peek.cpp (accepts, checked) |
| A3-2 | Sideways three-finger swipe off by one | blocker | fixed | gestures.py (checked) |
| A3-3 | Files 5,000-file folder freezes up to 3.75 s | blocker | fixed | kitefiles/view.py; 321 ms left in the rig, re-measure on the device |
| A3-4 | Escape in Task view changes the focused window | should | fixed | taskview.py |
| A3-5 | Task view search field grows with the query | should | fixed | taskview.py |
| A3-6 | Task view with 40 windows: labels cut, spacing | should | partly | labels fixed (compositor); spacing and sizes are the owner's call |
| A3-7 | Task view cannot be driven by arrow keys | should | fixed | taskview.py arrow keys, Tab, Enter, Delete (checkpoint 44; test_taskview_keyboard.py) |
| A3-8 | Titles unreadable with many windows | should | fixed | kite-switcher, kite-peek |
| A3-9 | Alt+Tab card shows windows behind it | should | fixed | kite-switcher |
| A3-10 | Minimised windows: grey slab, first Alt+Tab target | should | fixed | kite-switcher |
| A3-11 | Fixed blue and greys in compositor plug-ins | should | fixed | shell round (accent pushed to plug-ins) |
| A3-12 | Compositor text ignores text scale | should | fixed | shell round |
| A3-13 | No CJK font (as A2-9) | should | fixed | fonts-wqy-microhei |
| A3-14 | Hover previews of 18+ windows run off screen | should | fixed | kite-peek (as A2-14) |
| A3-15 | Desktop strip names, tooltips, wallpaper cache | should | fixed | taskview.py |
| A3-16 | Title alignment differs (left vs centred) | should | owner decision | kite-decor vs kiteui header bar |
| A3-17 | Oversize window opened unfitted once | should | partly | kite-place hardened; intermittent, not re-proved |
| A3-18 | Animation lengths above 150 ms; reduce_motion not tied to Battery saver | nice | owner decision | wayfire.ini [kite-animate] |
| A3-19 | New windows land exactly on top of each other | nice | fixed | kite-place |
| A3-20 | No icon in Alt+Tab misaligns the column | nice | fixed | kite-preview.hpp |
| A3-21 | Linear fades; shadow redrawn at every hover | nice | fixed | compositor 0.5.0 |
| A3-22 | Ninth desktop does nothing, silently | nice | fixed | desktops.py |
| A3-23 | Docstrings say one compositor watch, there are three | nice | open | wording only |
| A4-1 | Long sound output name breaks the Output row | blocker | fixed | widgets.py dropdown (ellipsize, checked) |
| A4-2 | Non-ASCII device names show as (null) | blocker | fixed | sound.py, quick.py |
| A4-3 | Tab walks the side bar, switching pages | should | fixed | app.py |
| A4-4 | Side bar does not fit at 1366 x 768 | should | fixed | app.py, settings.css |
| A4-5 | No CJK font | should | fixed | fonts-wqy-microhei |
| A4-6 | Files tabs: chosen tab gets least room | should | fixed | tabstrip.py |
| A4-7 | Files 'Type' column in Trash, search, Computer | should | fixed | view.py |
| A4-8 | Files has no Undo | should | fixed | kitefiles/undo.py (checked) |
| A4-9 | Files dialogs: no focus ring | should | fixed | kite-ui.css 2 px accent focus ring in dialogs (checked) |
| A4-10 | Dialogs look different in every app | should | fixed | kiteui dialog |
| A4-11 | About 'Check for updates' opens a terminal | should | fixed | about.py |
| A4-12 | No way to change your password | should | fixed | users.py (Settings gap build) |
| A4-13 | Network: no hidden network, VPN, flight mode | should | fixed | hidden network, VPN page (WireGuard; OpenVPN on the ISO 2026-12-02), flight mode (A2-17) |
| A4-14 | Date and time 12-hour while 24-hour is on | should | fixed | datetime.py |
| A4-15 | Drivers missing-list wording | should | fixed | drivers.py |
| A4-16 | Text Editor search matches pure yellow | should | fixed | kite-text style scheme |
| A4-17 | Terminal tabs a second row, Files' in the title bar | should | owner decision | decided 2026-12-02: tabs in the title bar in Files, Terminal and Text Editor (kiteui title tabs); being built, not yet in a commit |
| A4-18 | Side-bar icon weights, Drivers icon | should | fixed | pages/*.py |
| A4-19 | Settings search 'Nothing found' far from the field | should | fixed | app.py |
| A4-20 | Calculator 40-digit number runs off the display | should | fixed | kite-calc: the display scrolls, the answer shrinks before it scrolls (checked) |
| A4-21 | CJK file name takes six lines in Icons view | should | fixed | view.py |
| A4-22 | Files has no Open in Terminal | should | fixed | openwith.py (checked) |
| A4-23 | Drop-downs have different widths | nice | fixed | widgets.py: every drop-down DROP_WIDTH wide (checked) |
| A4-24 | Unselected segmented parts read as disabled | nice | fixed | kite-ui.css |
| A4-25 | Uppercase labels in some apps | nice | fixed | dialogs.py, kite-terminal |
| A4-26 | Conflict dialog wording | nice | partly | apps round (as A1-28) |
| A4-27 | Files menus: no icons or shortcuts | nice | fixed | kitefiles toolbar.py, window.py: menu icons and keys (checked) |
| A4-28 | Arabic file name shows extension first | nice | fixed | kitefiles names.py: a right-to-left name keeps its extension at the end (checked) |
| A4-29 | Files Computer view is a plain list | nice | fixed | kitefiles computer.py: tiles, as This PC (checked) |
| A4-30 | Archive contents list is bare | nice | fixed | kitefiles archive.py, dialogs.py: icon, size and date per file (checked) |
| A4-31 | Files 5,000 files: 'Loading…' 4 to 8 s | nice | needs hardware | re-check on the Chromebook |
| A4-32 | Screenshot window jumps; flat 'Save as' | nice | fixed | kite-screenshot-app |
| A4-33 | Task Manager widens when page names open | nice | fixed | kite-tasks: the page names never widen the window (checked) |
| A4-34 | Settings pages keep old scroll position | nice | fixed | app.py |
| A4-35 | Sign-in options: two cards for two rows | nice | on purpose | left on purpose |
| A4-36 | Your account: empty grey disc | nice | fixed | users.py |
| A4-37 | Wi-Fi password: no show eye | nice | fixed | network.py |
| A4-38 | Firmware: grey tick before any check | nice | fixed | firmware.py |
| A4-39 | Small wording and naming points | nice | fixed | Battery page name, App Centre, Terminal padding |
| A5-1 | Long account name pushes the login card off screen | blocker | fixed | kite-greeter |
| A5-2 | Login screen not reachable by keyboard | should | fixed | kite-greeter |
| A5-3 | Two-step login hides what is asked | should | fixed | kitelock/ui.py |
| A5-4 | Programmer text in login and lock errors | should | fixed | kite-greeter, auth.py |
| A5-5 | Login forces Papirus-Light | should | fixed | kite-greeter |
| A5-6 | No tooltips on the lock surface | should | fixed | kitelock/ui.py (visible labels) |
| A5-7 | Lock card grows when finger / face line appears | should | fixed | lock.css |
| A5-8 | Lock and login ignore text scale | should | fixed | lock.css |
| A5-9 | Accent not applied on first login (as A1-7) | should | fixed | kite-shell-init |
| A5-10 | Installer branding says 1.3.1 | should | fixed | branding.desc |
| A5-11 | Installer is the one dark, Qt-styled screen | should | fixed | branding, qss, fontconfig |
| A5-12 | Installer taskbar icon and pin | should | fixed | StartupWMClass=io.calamares.calamares (checked) |
| A5-13 | Two looks for the search field | should | fixed | kite-ui.css |
| A5-14 | Two tab models (title bar vs second row) | should | owner decision | decided 2026-12-02 as A4-17; being built |
| A5-15 | Files side-bar rows differ | should | fixed | files.css |
| A5-16 | Page title sizes differ | should | fixed | tasks.css, drivers |
| A5-17 | Button gradient on some buttons only | should | fixed | kite-ui.css |
| A5-18 | Dialog bottom corners square | should | fixed | gtk-apps.css |
| A5-19 | Filled glyph in the desktop menu | should | fixed | desktop.py |
| A5-20 | Ellipsised text with no tooltip | should | fixed | shell (tips.when_cut), login screen (each person's full name as a tooltip); the lock surface cannot show tooltips, so names there are shortened only (checked) |
| A5-21 | Tooltips: edge margin, light style, clock tooltip | nice | fixed | gtk-apps.css (light tooltip, checked) |
| A5-22 | Battery '76%' vs '76 %'; Log in vs Sign in | nice | fixed | lock/login round |
| A5-23 | Second row of people left-aligned | nice | fixed | kite-greeter |
| A5-24 | Hover tints differ | nice | fixed | apps round |
| A5-25 | Radius table small misses; docs disagree | nice | open | taskview.css, shell.css, DESKTOP2.md |
| A5-26 | Calendar marks today with a bar (as A2-27) | nice | fixed | as A2-27 (checked) |
| A5-27 | Toast shows no app icon; third button style | nice | fixed | notify.py: the app's icon from its desktop entry (checked) |
| A5-28 | App Centre and Drivers copy shared styles | nice | open |  |
| A5-29 | First-login docstring; Cantarell document font | nice | fixed | kite-shell-init |
| A5-30 | Missing CJK font (as A2-9) | nice | fixed | fonts-wqy-microhei |
### Settings gap table (reviewer 6), must and should rows

The 42 nice rows are not listed one by one; see section 5 for the groups.

| Id | Gap | Importance | Status | Where / note |
|---|---|---|---|---|
| G-1 | Second screen only / switch a screen off | must | fixed | display page |
| G-2 | Lid closed with a monitor attached | must | fixed | docked-lid code; needs a real dock to prove |
| G-3 | Sleep when idle | must | fixed | kite-idle-sleep, Battery page |
| G-4 | Power button | must | fixed | power.py (as A1-3) |
| G-5 | Low battery warning | must | fixed | system gap build |
| G-6 | Work Wi-Fi (802.1X) | must | fixed | 802.1X page and NM secret agent done; certificate-based TLS not confirmed |
| G-7 | VPN | must | fixed | VPN page: WireGuard; OpenVPN (network-manager-openvpn + -gnome's prompt for the secret agent) on the ISO, owner 2026-12-02; other plug-ins not |
| G-8 | Primary screen (where the taskbar sits) | should | fixed | kiteshell/screens.py: the taskbar on the main screen, Settings > Display (main_output) (checked) |
| G-9 | Hidden network | should | fixed | network.py |
| G-10 | Change your password | should | fixed | users.py (as A4-12) |
| G-11 | Microphone level meter | should | fixed | sound page |
| G-12 | Notifications page, per-app off | should | fixed | Settings > Notifications, per-app on or off (notifications.conf) (checked) |
| G-13 | Several keyboard layouts and a switch key | should | fixed | keyboard page |
| G-14 | Your own shortcuts | should | fixed | keyboard page |
| G-15 | When I close the lid (choice) | should | fixed | Battery page; 'Do nothing' is an owner decision |
| G-16 | Fixed IP, DNS, proxy | should | fixed | network page |
| G-17 | Volume per app | should | fixed | sound page (as A2-26) |
| G-18 | Printers page | should | fixed | printers.py |
| G-19 | About > Check for updates | should | fixed | as A4-11 |
## 3. Needs the owner

**Decided on 2026-12-02** (recorded in `docs/DESKTOP2.md`, "Decided
2026-12-02"):

- **VPN plug-ins** (G-7): OpenVPN on the ISO, `network-manager-openvpn` and
  `network-manager-openvpn-gnome` (the password prompt the shell's secret
  agent runs; 958 KB + 151 KB to download, 4.3 MB installed, nothing GNOME
  Shell or Evolution).
- **Bluetooth file transfer**: `bluez-obexd` on the ISO (4.7 MB to download,
  21 MB installed, Evolution's address-book libraries included; started only
  when used).
- **The white pointer**: DMZ-White (`dmz-cursor-theme`, 3.5 MB installed) is
  the default for new accounts, the login and lock screens and X11 apps.
- **Clock and calendar** (A2-16): the order from `kite-shell date_order`
  (Settings > Region), names in the chosen language, weeks from Sunday with
  mdy dates and from Monday otherwise.
- **Tabs** (A4-17, A5-14): in the title bar for Files, Terminal and Text
  Editor; being built.
- **Kept as built**: the extra auto-hide mode "overlap", the slideshow
  keeping one accent colour, the rows that appear on both Appearance and
  Accessibility, desktop pictures in Task view's layout.
- **The four 1.5.16 losses** the audit called blockers (A1-5, A1-7, A1-8,
  A1-10) are all back, so nothing needs accepting as gone.

**Still his call:**

1. **Spacing and animation lengths** (A3-6, A3-18). Task view spacing with
   many windows, and whether motion stays at 180 to 220 ms or goes to 150 ms;
   also whether Battery saver should switch on `reduce_motion`.
2. **Title alignment** (A3-16). Compositor bars put titles on the left (as
   Windows 11), our apps' header bars centre them. One rule for both.
3. **Default account picture** (A1-12). Fixed with one shared picture for
   everyone (`kiteui.Avatar`: a head and shoulders in the accent colour on a
   pale disc). Confirm it.
4. **Lid "Do nothing"** (G-15). The Battery page offers it for the lid and the
   power button; whether it should be offered at all (a closed laptop in a bag
   on battery) is his call.
5. **Screenshots saved without asking** (reviewer 4's "could be better").

## 4. Needs real hardware

The rig draws with software GL on a fast host and has stand-ins for NetworkManager,
BlueZ and UPower. These cannot be settled there:

- **Real frame times and judder**, and the battery cost of everything added
  in these rounds: idle dimming, idle sleep, the NM secret agent, the polkit
  agent, the lid watcher, low-battery warning, the shell guard, night light,
  the wallpaper slideshow, auto-hide. Idle wake-ups were 2 a minute at the
  audit; re-measure with these on.
- **Files in a 5,000-file folder** (A3-3, A4-31): 321 ms longest stall left in
  the rig; check on the Chromebook's eMMC and N4020.
- **Power button, lid, dock** (A1-3, G-2, G-15): the power key on the Chromebook's
  top row, lid closed with a monitor attached, lid after hibernate, a projector
  (G-1).
- **Idle dim and sleep, separate screen-off times, low battery warning,
  hibernate** (A1-4, A1-5, G-3, G-5).
- **A1-1 on a real install**: Settings > Date and time with timedated started
  on demand.
- **Brave** (A1-31): `brave://gpu`, hardware decode, Wayland or XWayland, web
  apps on their own taskbar buttons.
- **Finger and face sign-in** (fprintd, Howdy), real logind and real greetd
  (the rig used stubs and a mock), the lock screen on a second monitor,
  1920 x 1080.
- **Three-finger swipes** (A3-2 was fixed from a D-Bus trace, no touchpad).
- **Calamares past its first page** and the new branding on a real install.
- **802.1X and VPN against a real network** (now OpenVPN too: an `.ovpn`
  import and the password prompt), per-app volume and the microphone meter
  with real PipeWire, printers against CUPS.
- **Bluetooth file transfer with a phone** (obexd, both ways) and the
  hotspot with a real Wi-Fi card.
- **The white pointer** on the login screen, the lock screen and an X11 app
  after a real install (seen in the rig only).
- **earlyoom under real memory pressure** (A1-6), and the memory saved by A1-21
  on the 4 GB Chromebook.
- **kite-decor on X11 apps**, dragging and resizing by the bar, a second monitor
  with the taskbar on the main screen (G-8).
- **A3-17** (oversize window opened unfitted once): intermittent, not
  re-proved.

## 5. Open items for the next round

In the order he would meet them.

**Should, partly**

1. **A4-17 / A5-14** tabs in the title bar for Terminal and Text Editor
   (decided, being built).
2. **A3-6** Task view spacing with 40 windows (with his call on A3-18).
3. **A3-17** oversize window opened unfitted once (intermittent).

**Nice, open or partly**

- System: A1-32 `kite-resource-report` still labels XFCE, Xorg and lightdm
  (lines 40 to 42), A1-33 transitional package, A1-22 greeter's audio
  session (partly), A3-23 docstrings.
- Apps: A1-28 / A4-26 Files clash dialog wording (partly), A5-28 App Centre
  and Drivers copy shared styles.
- Shell: A5-25 radius table and docs disagree.
- Settings gaps (about 12 rows, reviewer 6): Num Lock at start, desktop
  names, three or more screens, double-click speed, a list of every file
  type, antialiasing and hinting, Hibernate in the quick-settings power menu.

**Housekeeping**

- Re-run the reviewers' screens on a fresh build: nothing in these passes
  was seen on screen.
- `kite-shell` should depend on `dmz-cursor-theme` (or kite-update install
  it) so that a 1.x computer upgraded without a new ISO gets the white
  pointer; until then `kite-shell-init` falls back to Adwaita there. The
  same for the system default pointer (`update-alternatives --set
  x-cursor-theme`), which only the ISO hook sets today.
- Rig containers from the audit were removed by the reviewers.
