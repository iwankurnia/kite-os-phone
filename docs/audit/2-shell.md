# Audit step 3, reviewer A (second reviewer): the shell

Reviewer au2, 2026-12-02. Area: taskbar, tray, quick settings and its Wi-Fi,
Bluetooth and sound-output pages, the clock's notifications and calendar
pop-up, notification pop-ups, Start, the desktop with its icons and menus,
the volume and brightness pop-up. Judged against the owner's 19-rule
checklist and the audit dimensions in `docs/DESKTOP2.md`, plus step 3b's
overflow stress test for this area.

How: own rig container `kite2-au2` (port 6102), compositor plug-ins built
and installed, `rig-sync kite-system kite-desktop kite-shell kite-storage`,
`rig-laptop`, `rig-session kite`, 1366 x 768 and text scale 1.25. The laptop
stand-ins were extended in the container only (15 more Wi-Fi networks with
long SSIDs in several scripts, 20 Bluetooth devices, 10 sound outputs, 12
tray items with a long tooltip, 41 running apps, 25 windows of one app, 30
notifications, 320 Start launchers, 104 desktop items). Screenshots are
`tests/rig/out/au2-*.png`. Rig limits: software GL, so nothing here says
anything about speed; CJK test strings show as boxes because no CJK font is
installed (that is itself finding A2-9); `wtype` drops the first character
it types (a rig artefact: `rig-keys` types fine); ImageMagick, Foot and Xfce
Terminal in Start come from the rig image, not the ISO.

## Findings

Severity: **blocker** (breaks a main flow or loses the desktop), **should**
(visible defect or a rule broken), **nice** (polish, or better than Windows
11 is within reach).

### Blockers

**A2-1. The taskbar pushes the tray, quick settings and the clock off the
screen when many apps run.** Rules 4, 12; 3b. With 41 running apps (6 pins +
35) the centred group grows past the bar: the right end (tray, quick-settings
button, clock) is pushed off the screen and the last app buttons are cut at
the edge, so notifications, the calendar, Wi-Fi, volume and power cannot be
reached with the mouse. About 21 running apps besides the pins are enough at
1366 x 768. Where: `kiteshell/panel.py` (group as the bar's centre widget,
no width limit), `kiteshell/taskbar.py`. Screenshots: `au2-26-taskbar-41apps`
(broken), `au2-25-taskbar-40` (16 apps, still fine). Fix: give the group at
most the bar's width less the right end and the gaps; when the next button
would not fit, show a "…" button at the group's end that opens a pop-up grid
of the remaining apps (Windows 11's taskbar overflow), never shrinking
buttons. The right end is fixed and never moves.

**A2-2. A notification pop-up comes up over the open quick settings or
notification centre and covers it.** Rules 5, 6; fit. `popup.toasts(False)`
hides the toast window when a panel pop-up opens, but `notify.put()` shows
that window again for every new or promoted card (`if not
win.get_visible(): win.show()`), so a notification arriving while quick
settings is open lands on the card's footer (Settings, Lock, Power) and takes
its clicks; with a queue of notifications this repeats every 5 s. Where:
`kiteshell/notify.py` `put()` (about line 912), `kiteshell/popup.py`
`toasts()`. Screenshots: `au2-74-toast-over-quick`, `au2-06-toasts-30` (over
the open calendar and list). This is the "notification arriving over an open
card" leftover in DESKTOP2's state section, still open. Fix: a
`suppressed` flag in the server that `popup.toasts()` sets; while it is set,
`put()` queues the card and never shows the window (the open centre lists the
new one already); on close, show the queue.

**A2-3. The shell died once in the stress run and nothing brought it back:
no taskbar, wallpaper, Start or notifications, only a dark screen and a
pointer.** Robustness; flow. It happened during the notification stress
(30 queued notifications, quick settings on the Wi-Fi page, then
`CloseNotification` for ids 1 to 60); three repeats of the sequence did not
crash it again, but each run printed GTK criticals from a double destroy of
the toast window (`notify.py:954: g_object_unref: assertion 'G_IS_OBJECT
(object)' failed`, `gtk_widget_unregister_window` ...), which is the kind of
fault that ends in a segmentation fault. `kite-autostart` starts
`kite-shell` once and never again, and the shell's output goes nowhere
(not in `session.log`), so the user cannot even log out from the panel.
Where: `kite-autostart` (`spawn()`), `kiteshell/notify.py` `gone()` /
`close()`. Screenshot: `au2-18-wifi-hover-long` (the screen after the
crash). Fix: restart `kite-shell` when it exits abnormally (rate-limited, for
example three times a minute) and send its stderr to the session log; in
`notify.py` destroy the toast window in one place only and drop the
reference first (`win, self.win = self.win, None; win.destroy()`), and make
`gone()` ignore a revealer that is already gone.

### Should

**A2-4. No keyboard focus ring anywhere in the panel's pop-ups.** Rule 18;
keyboard. Tab moves through quick settings, the calendar, the notification
list and the tray card with nothing on screen to show where the focus is:
`shell.css` sets `outline: none` on every bar, card, tile, row and footer
button and has no `:focus` rule. Start does have the 2 px accent ring.
Screenshot: `au2-65-focus-strip` (after Tab, Tab x4, and in the calendar).
Fix: start.css's ring (`outline: 2px solid @theme_selected_bg_color;
outline-offset: -2px`, radius of the element) on `:focus` for every button,
tile, row, switch and the calendar in `shell.css`; only on keyboard focus.

**A2-5. Windows' most used shortcuts are missing.** Keyboard; flow (Windows
11 is the floor). A tap on Super does nothing (Start is Super+Space only);
there is no Super+A (quick settings) or Super+N (notifications and
calendar), and the taskbar can never take the keyboard
(`KeyboardMode.NONE`, no Super+T / Super+B). Where:
`/usr/share/kite/shell/wayfire*.ini` `[command]`, `kiteshell/panel.py`.
Screenshot: `au2-67-start-arrows` (after a Super tap: nothing). Fix: bind
Super on its own (Wayfire takes a modifier-only activator, `<super>`, and
`modifier_binding_timeout` is already set) to `kite-shell-action start`,
Super+A to `quick-settings`, Super+N to `calendar`; later a keyboard mode for
the bar (arrow keys between buttons, Enter, Escape back).

**A2-6. Cut-off text has no tooltip.** 3b. Ellipsised names cannot be read
in full anywhere in the area: Start tiles (two lines then "…"), Wi-Fi,
Bluetooth and sound-output rows, the notification centre's summary and app
name. Where: `kiteshell/start.py` (tile labels), `kiteshell/quick.py` `Row`,
`kiteshell/clock.py` `row()`. Screenshots: `au2-50-start-tooltip` (pointer
on "Office AAAA…", no tooltip), `au2-16-wifi-scrolled`,
`au2-05-centre-few`. Fix: set the full text as the tooltip whenever the
label is ellipsised (`label.get_layout().is_ellipsized()` after
size-allocate, or simply always for these rows and tiles).

**A2-7. A notification in the centre cannot be clicked or read in full.**
Rule 6; flow. Clicking a notification in the list does nothing (Windows opens
the app or runs its default action) and a long body stops after three lines
with no way to expand it. `notify.invoke_past()` exists for exactly this but
nothing calls it. Where: `kiteshell/clock.py` `row()`. Screenshot:
`au2-05-centre-few`. Fix: make the row a button that calls
`server.invoke(id, "default")`; show the note's action buttons in the row;
a small chevron expands the body.

**A2-8. A long app name widens every notification card.** 3b; fit. The app
name label ellipsises but has no width limit, so the toast column grew from
360 px to about 372 px and moved left with a 55-character app name.
Where: `kiteshell/notify.py` (`who` label, about line 597, and the card
width). Screenshot: `au2-04-toasts-long` (compare `au2-03-toasts`). Fix: fix
the card's width (360 px, as Windows) and give every label in it
`max_width_chars` / `width_chars` so nothing asks for more.

**A2-9. No CJK font on the ISO: Chinese, Japanese and Korean show as empty
boxes.** 3b; consistency. Notification text, Wi-Fi names, Start tile names,
desktop file names and window titles in CJK are all tofu. The ISO list has
DejaVu, Roboto, Inter, JetBrains Mono and Noto Color Emoji only. Where:
`live/config/package-lists/kite-desktop.list.chroot`. Screenshots:
`au2-04-toasts-long`, `au2-16-wifi-scrolled`, `au2-52-desktop-100`. Fix:
add a CJK font; `fonts-noto-cjk` is complete but large, `fonts-wqy-microhei`
is small; the owner should pick (disk cost on a 32 GB eMMC against reading
names people send him).

**A2-10. Desktop icon labels are hard to read on the default wallpaper.**
Accessibility (contrast). Labels are near-white text (250, 250, 250) with a
thin grey halo on a near-white wallpaper (244, 247, 255). Where:
`kiteshell/desktop.py` (label drawing). Screenshot:
`au2-52b-desktop-labels-zoom`. Fix: choose the label style from the
wallpaper's brightness under the icon grid (kite-accent already samples the
wallpaper): dark text with a light halo on light wallpapers, white with a
2 px dark shadow on dark ones.

**A2-11. Start hides ordinary apps in the System folder.** Flow. Any app
whose categories include Utility, TextEditor or Archiving goes into
"System": Calculator is there today, and every Utility app installed from
App Centre (password managers, archive managers, note apps) will go there
too; all 200 stress apps with `Categories=Utility;` went into System, none
into All apps. Where: `kiteshell/start.py` `classify()`, line 114.
Screenshot: `au2-44-start-system-folder`. Fix: System only for System,
Monitor, Core, TerminalEmulator (and the settings list); Utility,
TextEditor, Archiving stay loose, as in Windows' All apps.

**A2-12. Two "Settings" in Start.** Consistency; flow. The Settings app and
the Settings folder sit side by side with the same name (known leftover,
still open). Where: `kiteshell/start.py` (`FOLDERS`). Screenshot:
`au2-38-start`. Fix: call the folder "Settings tools" or "Control panels",
or put the Settings app first inside the folder and drop the loose tile.

**A2-13. Quick-settings tile labels are cut at 11 characters.** Rule 5;
text scale 1.25. "Not connected" becomes "Not connect…" at 1.25, and most
real SSIDs are cut even at 1.0. Where: `kiteshell/quick.py` line 759
(`max_width_chars=11`). Screenshot: `au2-54-scale125-quick`. Fix: ellipsise
by the tile's width (the column is 100 px), not by a character count, and
put the tooltip on the whole tile.

**A2-14. Hover previews run off the screen with many windows of one app.**
3b (named by the owner). Eight windows of one app fill the whole screen
width; 25 windows run the strip past the right edge, the last thumbnails and
the card's right side are cut, and every title shows only "Rindfle…". Where:
the kite-peek plug-in (`compositor/kite-wayfire`), shared with reviewer B.
Screenshots: `au2-30-peek-8` (fits), `au2-28-peek-many` (cut). Fix: at most
as many thumbnails as fit with the gaps; beyond that a second row, or smaller
thumbnails down to a minimum and then a titles-only list, as Windows does.

**A2-15. Tray menus have a wide empty gutter and square corners.** Rules 9,
18; consistency. A tray item's menu (Dbusmenu shown as a GtkMenu) keeps
about 48 px empty on the left for icons and check marks the menu does not
have, and its corners show square patches outside the 8 px radius. Where:
`kiteshell/tray.py` (menu building), `shell.css` `menu.kite-menu`.
Screenshots: `au2-35-tray-menu`, `au2-35b-tray-menu-zoom`. Fix:
`menu.set_reserve_toggle_size(False)` when no item has an icon or toggle; an
RGBA visual and a transparent window background for the menu's toplevel (as
the desktop menu has).

**A2-16. The clock mixes a fixed date format with the locale's calendar.**
Consistency. The bar always shows DD/MM/YYYY and the pop-up English day and
month names from `clock.py`'s own tables, while `Gtk.Calendar` follows the
locale (in the rig's C locale the weeks start on Sunday under a British
date). Where: `kiteshell/clock.py` (`date_text`, `DAY_NAMES`,
`MONTH_NAMES`). Screenshot: `au2-02-calendar`. Fix: format with the locale
(`GLib.DateTime.format("%x")`, `%A`, `%-d %B %Y`) or with what Settings >
Date and time chose, and set the calendar's first weekday the same way.

### Nice

**A2-17. No Airplane mode tile.** Rule 5 (Windows' reference card has one).
Laptops on a plane switch Wi-Fi and Bluetooth off in one click on Windows.
Where: `kiteshell/quick.py`. Fix: a tile that turns both radios off
(NetworkManager's WirelessEnabled and BlueZ Powered, or rfkill) and back.

**A2-18. Wi-Fi errors are all "Could not connect".** Flow. A wrong password
is not told apart from a weak signal; there is no "Hidden network" entry and
no warning on an open network. Where: `kiteshell/quick.py` `failed()`,
`WifiPage`. Fix: map NM's state reason (NO_SECRETS, SUPPLICANT_TIMEOUT) to
"Wrong password" and keep the row open with the field; add "Hidden network"
at the end of the list.

**A2-19. Bluetooth devices without an icon get a phone.** Icons. Every
device that sends no Icon property shows a mobile phone. Where:
`kiteshell/quick.py` (device icon). Screenshot: `au2-20-bt-20`. Fix: fall
back to `bluetooth-symbolic`.

**A2-20. A burst of notifications trickles for almost a minute.** Flow. 30
notifications at once come up three at a time, oldest first, 5 s each.
Where: `kiteshell/notify.py`. Screenshot: `au2-09-after-esc`. Fix: past a
few in the queue, show the newest and one summary card "27 more
notifications" that opens the centre.

**A2-21. The notification centre does not group by app.** Rule 6. Windows
groups the list by app with a per-app clear. Where: `kiteshell/clock.py`.
Screenshot: `au2-11-toast-over-calendar` (the list). Fix: a small header per app with its
icon and a clear button.

**A2-22. Start's search results are not in natural order.** "Brave Web
Browser 108, 118 … 18, 188 … 8". Where: `kiteshell/start.py` (search
ranking). Screenshot: `au2-46-start-search-many`. Fix: natural sort key
(split digits) after the match score.

**A2-23. Tooltips are dark and very wide; one covers its own label.**
Consistency with Windows 11 light mode (light tooltip, dark text, wraps near
400 px). A long tray tooltip is about 640 px wide; the Bluetooth tile's
tooltip sits on the tile's own label. Where: theme / `gtk-apps.css`
(tooltip), `kiteshell/quick.py`. Screenshots: `au2-34-tray-tooltip-long`,
`au2-20a-quick`. Fix: light tooltip in the shell and the apps alike, a
`max-width` of about 400 px, and tooltips above the pointer in the cards.

**A2-24. Mixed icon weights in the desktop menu.** Rule 8. "Next desktop
background" uses a filled play glyph among outline icons. Where:
`kiteshell/desktop.py` (menu icons). Screenshot: `au2-51-desktop-menu`.
Fix: an outline "skip forward" icon in the KiteOS theme.

**A2-25. The taskbar's right-click menu differs from the desktop's.**
Consistency. No icons and no app-name row ("Files" with its icon, as
Windows); the desktop menu has icons. Where: `kiteshell/taskbar.py`.
Screenshot: `au2-72-taskbar-rightclick`. Fix: same menu class and icon
column as the desktop menu, with the app's name and icon as the first row.

**A2-26. No per-app volume.** Rule 5. Windows' sound-output page has the
volume mixer. Where: `kiteshell/quick.py` `OutputPage`. Fix: a short list of
streams with their own sliders under the outputs (read when the page opens,
as now).

**A2-27. Today loses its mark when another day is clicked.** The accent bar
is drawn on the selected day, so a click on the 20th moves it and today
looks like any day. Where: `kiteshell/clock.py`, `shell.css`
`calendar:selected`. Fix: mark today with `Gtk.Calendar.mark_day()` and a
`:marked`-style rule; keep a separate, quieter selection.

**A2-28. Right-to-left notifications are aligned left.** Arabic summaries and
bodies sit at the left of the card. Where: `kiteshell/notify.py`,
`kiteshell/clock.py` (labels with `xalign=0`). Screenshot:
`au2-04-toasts-long`. Fix: xalign from the text's direction
(`Pango.find_base_dir`).

**A2-29. "(null)" as a sound output's name.** When pactl reports
"(null)" as a description the row says so. Where: `kiteshell/quick.py`
`parse_sinks()`. Fix: treat "(null)" as empty and fall back to the node name.

**A2-30. Stale comment.** `shell.css`'s header says bar buttons are 32 px
high; they are 40 x 36. Fix the comment.

## Not mine, seen on the way (for reviewer B)

- All 41 test windows opened at the same spot, exactly on top of each other
  (`au2-25-taskbar-40`), and a plain GTK window with client-side decoration
  showed a heavy black shadow band (same screenshot): window placement and
  decorations.

## Already better than Windows 11

- Wi-Fi password and Bluetooth **pairing inside quick settings** (Windows
  sends you to Settings to pair a new device).
- The **battery line shows time left** next to the percentage and opens
  Settings > Battery.
- **Do not disturb is both a tile and a button** in the notification header.
- The **notification list grows to the height the calendar leaves** and
  scrolls; Windows' is a fixed size.
- **Start searches Settings pages too**, with an empty state that says what
  happened ("No apps or settings match").
- The **volume pop-up shows the number** and has a calm capsule;
  **"Microphone off"** is spelt out.
- The **desktop right-click menu is one level**: no "Show more options".
- The **tray overflow** opens a tidy 4-column card that keeps Escape order
  (menu first, then the card).
- **Nothing runs while closed**: the pop-ups listen only while open (checked
  in the code; not measured here).

## Could be better than Windows 11 (proposals for the owner to veto)

- **Wrong-password recovery inline** (A2-18): keep the row open with the
  field focused and the reason, instead of a toast.
- **Burst collapse** (A2-20): one "N more" card, which Windows does not do.
- **Taskbar overflow** (A2-1) that shows the same previews on hover as the
  bar's buttons.
- **Per-app volume in the same card** (A2-26) without a separate mixer
  window.
- **Desktop labels that adapt to the wallpaper** (A2-10), which Windows does
  not do either.

## Counts

Blocker 3 (A2-1 to A2-3), should 13 (A2-4 to A2-16), nice 14 (A2-17 to
A2-30).
