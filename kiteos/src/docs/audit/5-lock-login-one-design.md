# Audit step 3, reviewers E and F, and step 3b's tooltips

Reviewer au5, 2026-12-02. Areas: (E) the lock screen with its finger and
face states, the login screen against the mock greetd, the installer launch
(Calamares on Wayland and its branding), first-login set-up
(`kite-shell-init`) and the security wording; (F) "one design": the same kind
of element from every area side by side; (3b) every tooltip with very long
text near each screen edge. Judged against the owner's 19-rule checklist,
the radius table and the audit dimensions in `docs/DESKTOP2.md`.

How: own rig container `kite2-au5` (port 6105) with libgtk-session-lock0,
python3-pampy, PipeWire, `rig-sync kite-system kite-desktop kite-shell
kite-storage`, `rig-laptop`, `rig-session kite`, 1366 x 768 (and text scale
1.25 once). Added in the container only: Calamares 3.3.14 with
calamares-settings-debian, qt6-wayland and the QML modules (as the ISO's
`kite-live.list.chroot` has them) plus the branding from
`live/config/includes.chroot/etc/calamares`; a logind stand-in
(`python3 -m dbusmock --system --template logind`) so the Sleep, Restart and
Shut down buttons appear; PAM stubs for a finger and a face in
`/etc/pam.d/kite-lock-signin` (pam_echo with pam_fprintd's or Howdy's own
words, then a pam_exec script that waits 8 s and fails, or succeeds when
`/tmp/fp-ok` exists). The login screen ran in `cage -s` (through
`kite-greeter-cage`, headless) against `tests/shell/test_greeter_mockgreetd.py`,
and once with `--window` inside the session for pointer tests. Screenshots
are `tests/rig/out/au5-*.png`. Rig limits: software GL; the compositor
plug-ins were not built in this container, so compositor-drawn title bars
are not judged here; `wtype` drops the first key after it connects (typed
with a Shift press first, or with `rig-keys`).

Seen working: lock and unlock with the password, wrong password message
and fresh box, Escape back to the clock, first key of the password kept,
Caps Lock hint, battery tag, Sleep button with logind, finger and face
"waiting" and "failed" states, retry by clicking the picture, unlock by the
finger stub, the watcher starting a new lock screen within a second after
`kill -9` of the lock screen (screen stayed covered), nothing left in memory
after unlock. Login: password, wrong password, two-step (password, note,
visible code), no-password account ("Log in"), session chooser, power
buttons, last person and session remembered. First login: theme, icons,
fonts, cursor, button layout, gtk.css import, desktop.json and scale written
for a fresh account. Calamares opens on the Wayland session from
`kite-install`.

## Findings

Severity: **blocker** (breaks a main flow or puts a screen off its edge),
**should** (visible defect or a rule broken), **nice** (polish).

### Blocker

**A5-1 · Fit (rule 12), states: long names · blocker.** One account with a
long full name ("Raden Ajeng Kartini Sosroningrat-Wirjodiningrat
Vierundzwanzig") makes the login screen's people list as wide as that name
times three (the FlowBox is homogeneous and the label never ellipsises), so
the card runs off the right edge of a 1366 x 768 screen: the third person
and the card's right side are cut off.
Where: `kitelock/ui.py`'s users in `kite-greeter` (`person_button`, the
`Gtk.FlowBox(homogeneous=True)` in `build`).
Screenshot: `au5-login-people.png` (compare `au5-login-people5.png`).
Fix: ellipsise the person label (`set_ellipsize(END)`, `set_max_width_chars(16)`)
and give the button the full name as its accessible name (tooltips do not
show here, see A5-6); cap the card width (for example 520 px) so the list
wraps instead of growing.

### Should

**A5-2 · Keyboard and focus · should.** On the login screen nothing but the
box can be reached from the keyboard: the people, the session chooser and
the power buttons all have `set_can_focus(False)`, and Tab, arrows and
Return do nothing. A keyboard-only user cannot switch to another person.
Where: `kite-greeter` (`person_button`, `build_session_chooser`,
`kitelock/ui.py` `round_button`).
Screenshot: `au5-login-tab2.png` (after Tab x 3, Right, Down, Return).
Fix: let the people and corner buttons take focus (with a visible ring, as
kite-ui.css's buttons have), or arrow keys Up/Down to move through the people
as Windows' sign-in screen does; keep the box focused at start.

**A5-3 · Flow, states · should.** The two-step login hides what is asked:
the box's only label is its placeholder, and GTK 3 hides the placeholder
while the box has the focus, which it always has. After the password the
card says "A code has been sent to your phone." over an empty box with no
"Code" anywhere. The lock screen's "Password" hint is invisible for the
same reason (minor there).
Where: `kitelock/ui.py` `Card.ask`.
Screenshot: `au5-login-code.png`.
Fix: show the prompt as a small label above or inside the row
(`kl-prompt`), or keep the placeholder by focusing only on the first key.

**A5-4 · Wording, states: error · should.** When greetd goes away the card
says "The login service is not answering (lost greetd: [Errno 32] Broken
pipe)." and every control stays disabled: a dead end with programmer text.
Same pattern: "That did not work: %s" for power actions, the lock screen's
"(PAM is missing)" and "(%s)" with an exception class name.
Where: `kite-greeter` (`show`, `power`), `kitelock/auth.py` (`UNAVAILABLE`,
the last `except`).
Screenshot: `au5-login-broken-crop.png`.
Fix: plain words only ("The login service has stopped. Restart the
computer."), the detail to the log; offer Restart in the card; for the lock
screen "The password cannot be checked on this computer. Ask the person who
looks after it." Never put a Python error class on screen.

**A5-5 · Icons (rule 8), one design · should.** The login screen forces
`Papirus-Light` (`gtk-icon-theme-name`) while the desktop, Start and the
lock screen use the KiteOS theme. The same controls look different on the
two screens: the arrow in the box is a bold Papirus arrow at login and a
thin KiteOS arrow on the lock screen; the session button shows a monitor
with a slash and a solid triangle at login, a plain monitor and a chevron
in the session.
Where: `kite-greeter` (`run`, settings after `Gtk.init_check`).
Screenshots: `au5-login-first.png` against `au5-lock-card.png` and
`au5-login-window.png`.
Fix: set `KiteOS` (it inherits Papirus-Light, so nothing goes missing).

**A5-6 · Tooltips (3b), flow · should.** Tooltips cannot be shown on the
lock screen at all: GTK logs "Couldn't map as window ... as popup because it
doesn't have a parent" (a session-lock surface has no xdg parent for a
popup). The battery tag, the Sleep moon and, worst, the finger-or-face
picture ("Try your fingerprint again") never explain themselves, so nobody
learns that the picture is a button.
Where: `kitelock/ui.py` (`round_button`, `Card.set_signin`, `set_battery`),
`kite-lock` (`add_monitor`).
Screenshot: `au5-lock-finger-states.png`, `au5-lock-finger-retry.png`.
Fix: no tooltips on the lock surface; give the retry picture a visible label
("Try again" link button beside the message) and the Sleep button a text
label or a caption under it, as Windows' lock screen does.

**A5-7 · Motion: no jump (rule 7, audit) · should.** The lock card grows by
about 11 px when the finger or face line appears (a 32 px button beside the
message plus the Caps Lock line do not fit the 40 px kept free), so the card
and the clock above it move up when the reader starts; the login card grows
6 px when a two-line error comes. The code says the card "does not change
size when a message or the Caps Lock hint comes and goes".
Where: `lock.css` (`.kl-status { min-height: 40px }`), `kitelock/ui.py`
`Card.__init__`.
Screenshot: `au5-lock-card.png` (card 260 to 545) against
`au5-lock-finger-retry.png` (254 to 550), `au5-lock-caps.png`.
Fix: `min-height: 58px` for `.kl-status` (32 px line + 2 + caps 16 + 8), or
put the sign-in picture to the left of the box row instead of in the
status area.

**A5-8 · Accessibility: text scale 1.25 · should.** Lock and login ignore
the text size setting: every size in `lock.css` is in px (`kl-name` 20px,
`kl-message` 13px, `kl-time` 92px), so at text scale 1.25 only the box gets
wider, the words stay the same size.
Where: `packages/kite-shell/usr/share/kite/shell/lock.css`.
Screenshot: `au5-lock-long-scale.png` (middle and right: 1.25).
Fix: pt for text (`kl-name` 15pt, `kl-message` 10pt, `kl-caps` 9pt, the
large clock may stay px).

**A5-9 · Colour: accent from the wallpaper (desktop, lock, login) ·
should.** A new account's first session keeps Fluent-Light's own blue: the
first-login set-up writes desktop.json and the theme but never runs
`kite-accent`, and the shell only runs it when desktop.json changes. In the
rig the accent stayed `Fluent-Light` until `kite-accent` was run by hand
(then `KiteOS-Accent-A`, #2760f2 from bloom.jpg). The lock screen inherits
the wrong accent too.
Where: `kite-shell-init` (`main`), `kiteshell/wallpaper.py` (`start`).
Screenshot: `au5-lock-card.png` (Fluent blue) against
`au5-shell-start.png` (after kite-accent).
Fix: run `/usr/lib/kite/desktop/kite-accent` once at the end of the first
login set-up (or let the wallpaper module run it at start when the theme is
not a `KiteOS-Accent-*` one).

**A5-10 · Installer branding · should.** Calamares says "Welcome to the
KiteOS 1.3.1 installer" and its requirement texts say "KiteOS 1.3.1": the
branding version is three releases stale for a 2.0 desktop. Product,
support and release-notes links point at debian.org.
Where: `live/config/includes.chroot/etc/calamares/branding/kite/branding.desc`
(`version`, `shortVersion`, `versionedName`, the URLs).
Screenshot: `au5-installer.png`.
Fix: fill the version at build time from the kite-shell/kite-system
version (`build.sh` already knows it) and point the URLs at the KiteOS
GitHub page.

**A5-11 · One design (rule 18), colour (never a fixed blue) · should.** The
installer is the one dark screen of a light desktop: sidebar #141821 with a
fixed #2b5797 highlight, Qt's own grey bevelled buttons, Qt's own title bar
(small glyphs, not the 46 px caption buttons), DejaVu Sans instead of Inter.
No Qt platform theme is on the ISO (package I) and fontconfig has no
`sans-serif` to Inter alias, so `fc-match sans-serif` gives DejaVu Sans for
every Qt app.
Where: `branding.desc` (`style:`), `stylesheet.qss`,
`live/config/package-lists/kite-live.list.chroot` (no
`qt6-gtk-platformtheme`), no `/etc/fonts/conf.d` file from KiteOS.
Screenshot: `au5-installer.png`.
Fix: light sidebar (`SidebarBackground` the theme's page grey,
`SidebarBackgroundCurrent` the accent soft fill, text dark), a qss for 36 px
buttons with 5 px corners; `qt6-gtk-platformtheme` and
`QT_QPA_PLATFORMTHEME=gtk3` in `kite-install` (keeps Fluent's colours and
Inter); a KiteOS fontconfig file preferring Inter for `sans-serif`.

**A5-12 · Taskbar (rule 4) · should.** The installer gets a generic square
on the taskbar and does not join the pinned "Install KiteOS" button: its
Wayland app id is `io.calamares.calamares`, the launcher says
`StartupWMClass=calamares`.
Where: `live/config/includes.chroot/usr/share/applications/kite-install.desktop`.
Screenshot: `au5-installer.png` (taskbar).
Fix: `StartupWMClass=io.calamares.calamares` (or teach the taskbar's
matcher the reverse-DNS form).

**A5-13 · One design: fields (rule 18) · should.** The search field of a
page has two looks: Files' is white with a 1 px line (`kite-field`), while
Settings', Task Manager's and App Centre's are grey fills with no line
(`kite-pill` entry or their own). Task Manager's is 24 to 28 px, the others
36. Placeholders differ too ("Search Home", "Search settings", "Type a name
to search", "Search for apps, for example ...").
Where: `kite-ui.css` (`entry.kite-pill`, `entry.kite-field`), Files'
toolbar, `kite-tasks`, `kite-app-centre` (`entry.kite-ac-search`, 32 px).
Screenshot: `au5-one-controls.png` (FIELDS row).
Fix: one page-search style (Windows 11: white field, 1 px line, accent line
when focused), one height (32 or 36 px), "Search <thing>" wording.

**A5-14 · One design: tabs (rule 18) · should.** Two tab models: Files puts
Edge-like tabs in the title bar (32 px, 8 px top corners, curved feet);
Text Editor and Terminal put a second row of 28 px rounded-rectangle chips
under the header bar.
Where: `files.css` (`.kite-files-tab`), `apps.css`
(`notebook.kite-tabs`).
Screenshots: `au5-tabs.png`, `au5-tabs-text.png`.
Fix: pick one (Windows 11's Notepad and Terminal now use title-bar tabs like
Files); the chip row also costs Text Editor 32 px of height at 768.

**A5-15 · One design: side bars (radius table) · should.** Files' side-bar
rows are 32 px with 4 px corners; Settings', Task Manager's and App Centre's
are 38 px with 5 px, as the table says ("Side-bar row (Settings, Task
Manager, App Centre, Files) 36 to 38 px, 5 px").
Where: `files.css` line 126.
Screenshots: `au5-app-files.png`, `au5-app-settings.png`.
Fix: `min-height: 36px; border-radius: 5px`.

**A5-16 · One design: type ramp · should.** Page titles are 20 pt in
Settings, App Centre and Screenshot, 15 pt in Task Manager
(`.kite-tasks-page-title`), 13 pt in Drivers (`.kite-drivers-head`); the
design says 24 to 28 px (18 to 21 pt). The header titles also differ:
Calculator's is left-aligned beside a button, Text Editor's and Image
Viewer's are two lines, Task Manager and Screenshot have none.
Where: `tasks.css` line 58, `kite-drivers` line 347, the apps' header code.
Screenshots: `au5-one-headers.png`, `au5-sheet2.png`, `au5-sheet3.png`.
Fix: `kite-title` (20 pt) for every page title; title alignment one way
(centred as the others, or all left as Windows 11).

**A5-17 · One design: button gradient · should.** The owner's "slight
gradient" reaches only `kite-pill`/`kite-round` buttons and accent
buttons. Flat instead: neutral dialog buttons (a later rule in
`kite-ui.css`, `messagedialog .dialog-action-area button { background-image:
none }`, wins over the gradient rule above it), the lock and login buttons,
quick settings' foot and chooser buttons, Start's round buttons, Settings'
drop-downs, App Centre's own `kite-ac-button`. Side by side the dialog's
Cancel is flat next to a gradient Save.
Where: `kite-ui.css` (dialog block), `lock.css`, `shell.css`, `start.css`,
`settings.css`, `kite-app-centre`.
Screenshots: `au5-dialog-text.png`, `au5-dialog-zoom.png`,
`au5-one-controls.png`.
Fix: one rule for every clickable neutral and accent button (keep flat only
for flat/toolbar buttons), and drop `background-image: none` from the
dialog block.

**A5-18 · Shapes: dialogs 8 px · should.** Message dialogs have rounded
top corners and square bottom corners (`decoration { border-radius: 8px 8px
0 0 }` in `gtk-apps.css`); on a 375 x 160 dialog this reads as a mistake
next to menus, cards and notification cards, which are rounded all round.
Where: `gtk-apps.css` (`decoration`), `kite-ui.css` (`dialog`).
Screenshot: `au5-dialog-corners.png`.
Fix: for `messagedialog` and `dialog` windows, round all four corners (the
dialog content has no edge-to-edge child that needs clipping), or let the
compositor's kite-decor round the bottom.

**A5-19 · Icons: one weight per row (rule 8) · should.** The desktop menu's
"Next desktop background" has a filled media-skip glyph among outline
1.5 px icons.
Where: `kiteshell/desktop.py` (the menu's icon name) or the KiteOS icon
`media-skip-forward-symbolic`.
Screenshot: `au5-one-menus2.png`.
Fix: an outline glyph (or the KiteOS theme's own outline skip icon).

**A5-20 · Tooltips (3b): ellipsised text with no tooltip · should.** The
audit expects "text ellipsised with a tooltip". None here: desktop icon
labels (`Laporan_K euangan_...`, nothing on hover), Start tile labels and the
user name in Start's footer, Task view desktop names, the lock and login
names. The taskbar's tooltip is cut by `short()` with three full stops
("...") instead of showing the full title.
Where: `kiteshell/desktop.py` (around line 594), `kiteshell/start.py`
(1012, 1074), `kiteshell/taskview.py` (232), `kiteshell/taskbar.py`
(`short`).
Screenshots: `au5-tip-desktop2-crop.png`, `au5-tips-bar.png` (top row).
Fix: set the full text as tooltip when the label is ellipsised (a
`query-tooltip` that checks `get_layout().is_ellipsized()`); let tooltips
wrap rather than cut, and use "…" where text is cut.

### Nice

**A5-21 · Tooltips (3b) · nice.** GTK slides a long tooltip to the screen
edge with no margin (Files' 640 px two-line tooltip ends at x 1366; the
"Large icons" one touches the right edge); a tooltip under a button at the
bottom of a maximised window is placed over the taskbar's clock. Tooltips
are Fluent's dark grey while every surface is light (Windows 11 light mode
draws light tooltips). The clock has no tooltip (Windows shows the full
date). All tooltips stayed on screen and wrapped: none went off an edge.
Where: `gtk-apps.css` (`tooltip`), `kiteshell/clock.py`.
Screenshots: `au5-tip-files-right-crop.png`, `au5-tip-bottom-right-crop.png`,
`au5-tips-top.png`, `au5-tips-bar.png`.
Fix: `tooltip { margin: 6px; }` and a light tooltip (`@theme_base_color`,
1 px `@borders`, the 8 px panel shadow); `max-width` about 400 px; the full
date as the clock's tooltip.

**A5-22 · Wording · nice.** Battery shown as "76%" on the lock screen and
"76 %" (with "4 h 12 min left") in quick settings and its tooltip. "Log in"
(button, window title "KiteOS login") beside "Sign-in options" in Settings;
pick one verb (Windows: "Sign in"). `signin.waiting_words()` is unused.
Where: `kitelock/ui.py` `Screen.set_battery`, `kite-greeter`, `kitelock/signin.py`.
Screenshots: `au5-lock-card.png`, `au5-one-popups.png`.

**A5-23 · Centred group · nice.** The login screen's second row of people
is left-aligned under a centred first row (Budi, Kite Owner, No Password /
Siti, Two Step).
Where: `kite-greeter` (FlowBox).
Screenshot: `au5-login-people5.png`.
Fix: one centred `Gtk.Box` per row, or `halign=CENTER` children in a box.

**A5-24 · Hover tints · nice.** The same "hover a flat thing" fill is 4 %
(quick tiles), 5 % (choosers, folder title), 6 % (panel, Start's popover
hover is 10 %), 8 % (caption buttons in other apps, `gtk-apps.css`) and 10 %
(caption buttons in KiteOS apps, `kite_fill_hover`). Side by side the
caption hover differs between Text Editor and a non-KiteOS GTK app.
Where: `shell.css`, `start.css`, `kite-ui.css`, `gtk-apps.css`.
Fix: two named tints (hover 6 %, pressed 9 to 10 %) used everywhere.

**A5-25 · Radius table, small misses · nice.** Task view's close button
22 px has 4 px (table: 20 to 24 px, 3 px); Task view's rename box 20 px has
4 px while the desktop's rename box has 3 px; quick settings' chooser rows
are 44 px with 4 px (l step: 6 px); the calendar card (`.kite-subcard`) is
12 px while the table puts the calendar panel with cards at 8 px. The docs
disagree with themselves: `kite-ui.css`'s header lists tooltips under
"panel 8 px", the table says 5 px; checklist rule 4 says 4 px taskbar
corners, the table and `shell.css` give the 36 px task button 5 px.
Where: `taskview.css` (60-80), `shell.css` (312-317, 423), `kite-ui.css`
header, `docs/DESKTOP2.md`.

**A5-26 · Selection without marker bars (rule 18) · nice.** The calendar
marks today with an accent bar under the number; Windows 11 fills the day
with an accent circle.
Where: `shell.css` (`calendar:selected` background-image).
Screenshot: `au5-one-popups.png`.

**A5-27 · Notifications · nice.** The toast shows no app icon, the history
shows a generic bell for every app; the toast's first action is an accent
soft fill, a third "primary" style beside accent and neutral.
Where: `kiteshell/notify.py`, `kiteshell/clock.py`, `notify.css` (111-114).
Screenshot: `au5-one-menus.png`, `au5-sheet-shell.png`.
Fix: the app's icon (from the desktop entry) in both; neutral buttons as in
Windows 11 toasts.

**A5-28 · Shared styles copied · nice.** App Centre and Drivers carry their
own `.kite-card`, `.kite-badge` (App Centre makes it a grey tag, the shared
one is an accent counter) and button rules instead of `kite-ui.css`, so
they drift (32 px compact buttons, 4 px search field).
Where: `kite-storage/usr/bin/kite-app-centre` (683-726),
`kite-system/usr/sbin/kite-drivers` (347-357).

**A5-29 · First login · nice.** `kite-shell-init`'s docstring says "Every
login: nothing" but the button layout and gtk.css import run every login;
`document-font-name` is left at Cantarell 11, which KiteOS does not ship
(set it to "Inter 10").
Where: `kite-shell-init`.

**A5-30 · Missing CJK font (already A2-9) · nice here.** Chinese in a file
name shows as boxes in Text Editor's title and in Files' tooltip.
Screenshot: `au5-tips-top.png`, `au5-tip-files-right-crop.png`.

## Better than Windows 11 (for the owner)

- The lock screen keeps the first key typed on the clock as the first
  character of the password (Windows drops it).
- A finger or a face is tried beside the password box, never instead of it;
  a miss leaves the box ready (Windows switches modes).
- The lock screen keeps the screen covered and restarts itself if killed
  (seen: `au5-lock-kill.png`).
- One look for lock and login (same card, clock and corners).

Could be better than Windows: show the Wi-Fi state beside the battery on the
lock screen, and a "Back" from the card that also works by clicking the
picture (today only Escape or a minute without keys).

## Not verified

Real logind, fprintd and Howdy (stubs only); greetd itself (mock); the
greeter's scale through `kite-scale --greeter`; `/var/lib/kite/login-accent.css`
(absent in the rig, so the login screen showed Fluent's blue); Calamares past
its first page (the rig has no disk); a second monitor on the lock screen;
1920 x 1080.
