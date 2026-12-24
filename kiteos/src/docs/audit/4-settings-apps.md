# Audit 4: Settings and the apps (reviewers C and D, step 3 and 3b)

Reviewer 4, 2026-12-02. Rig container `kite2-au4` (port 6104), 1366 x 768,
`rig-sync kite-system kite-desktop kite-shell kite-storage`, `rig-laptop`,
then `rig-session kite`. Extra packages in the container only:
`libgtk-session-lock0 python3-pampy pipewire wireplumber pipewire-pulse`
(and gcc and friends, installed by `rig-keys` itself).

Stand-ins extended in this container only (nothing in `tests/rig` changed):
15 more Wi-Fi networks (long SSIDs in Indonesian, German, Chinese, Arabic,
emoji), 20 Bluetooth devices (6 paired), 10 extra sound outputs (one 82
characters long, one German with umlauts, one Chinese), a fake Intel +
NVIDIA PCI pair with stand-in `kite-gpu` / `kite-nvidia` (Graphics page) and
a stand-in `fwupdmgr` (Firmware page), a 5,000-file folder, a folder of
long mixed-script file names, a 123 GB sparse file, zip and tar.gz archives.
Keys were sent with `rig-keys` (real key codes) unless noted.

Screenshots: `tests/rig/out/au4-*.png` (not in git).

Severity counts: **2 blocker, 20 should, 17 nice**.

## Findings

Ranked: blockers first, then shoulds by how often a person meets them.

### Blockers

**A4-1. Sound: a long output name breaks the Output row.** Rule 12 (fit),
3b. Severity: **blocker**.
What: with one output named like a real Intel HDMI sink (82 characters),
the Output drop-down asks for the width of its longest item. At text scale
1.0 the row's title is squeezed to "…"; at 1.25 the chosen name
("Speakers") is drawn outside the card, to the left, over the gap between
side bar and page, and the drop-down shows only "…". Real laptops have
names this long ("Tiger Lake-LP Smart Sound Technology Audio Controller
HDMI / DisplayPort 3 Output"), so this is the normal case, not a stress case.
Where: `kitesettings/widgets.py` `dropdown()` (a `Gtk.ComboBoxText` with no
ellipsizing), `kitesettings/pages/sound.py:32`.
Screenshots: `au4-s-sound.png`, `au4-s125-sound.png`, `au4-s-sound-menu.png`.
Fix: in `dropdown()` set the cell renderer's `ellipsize = END` and a
`max-width-chars` (about 28), keep the requested width as the natural
width, and give the row title a minimum it never goes under. The same fix
makes every drop-down the same width (A4-34).

**A4-2. Sound: any device name with a non-ASCII letter shows as "(null)".**
Rule 3b (mixed scripts). Severity: **blocker**.
What: `pactl 17 -f json` refuses non-ASCII bytes ("Invalid non-ASCII
character: 0xffffffc3" on stderr) and writes `(null)` for the description,
in any locale. "Lautsprecher_des_Kopfhörerverstärkers" and "内置扬声器"
are listed as "(null)". Bluetooth headphones named on a phone usually carry
a curly apostrophe ("Iwan’s AirPods Pro"), so everyday devices hit it.
Where: `kitesettings/sound.py` (`pactl -f json list sinks|sources`) and
`kiteshell/quick.py:277` and `:1192` (the quick-settings output chooser).
Screenshot: `au4-s-sound-menu.png`.
Fix: when a description is `(null)` (or always), read names from plain
`pactl list sinks` (UTF-8 text, `Description:` lines) or from
`pw-dump`; keep the JSON for the rest. Add a test with a non-ASCII sink.

### Should

**A4-3. Settings: Tab walks the whole side bar, switching page at every
step.** Keyboard and focus. Severity: should.
What: from the side bar, Tab moves to the next page and opens it (Battery,
Keyboard, Mouse and touchpad ... About): 16 presses before focus reaches
the page. Every step runs that page's `shown()` (Bluetooth makes the
computer visible, Network rescans). Once inside a page, Tab also stops on
rows that do nothing ("KiteOS version", "Web browser: None installed").
Where: `kitesettings/app.py` (side bar list, browse mode).
Screenshots: `au4-k-tab1.png`, `au4-k-tab5.png`, `au4-k-tab11.png`,
`au4-k-tab15.png`, `au4-s125-apps.png`.
Fix: as Windows 11: arrow keys move in the side bar, Enter or a click opens
a page, Tab leaves the side bar for the page's first control; rows without
an action are not focusable.

**A4-4. Settings: the side bar does not fit at 1366 x 768.** Rule 12.
Severity: should.
What: 16 pages at 40 px each plus the search field need about 730 px; the
window is 716 px high, so About is cut in half. Opening `kite-settings
about` selects a row that is off screen. At text scale 1.25 "Mouse and
touchpad" becomes "Mouse and touch...".
Where: `kitesettings/app.py`, `settings.css` (side bar row height and
spacing, side bar width).
Screenshots: `au4-s-network.png`, `au4-s-firmware.png`,
`au4-s125-sound.png`.
Fix: 36 px rows with 2 px gaps (Windows 11's own), which fits 16 rows; scroll
the selected row into view; let the side bar grow with the text size.

**A4-5. No Chinese, Japanese or Korean font on the ISO.** Rule 3b. Severity:
should.
What: Chinese Wi-Fi names, Bluetooth names and file names are boxes
(tofu) everywhere.
Where: `live/config/package-lists/kite-desktop.list.chroot` (fonts:
dejavu-core, roboto, inter, jetbrains-mono, noto-color-emoji only).
Screenshots: `au4-s-network-many.png`, `au4-s-bluetooth.png`,
`au4-f-long.png`, `au4-f-long-list.png`.
Fix: add a CJK fallback: `fonts-wqy-microhei` (about 5 MB) if size matters,
`fonts-noto-cjk` for the best look. Arabic and emoji already render.

**A4-6. Files: with many tabs the chosen tab gets the least room.**
Rule 3b (9 and 30 tabs), rule 18. Severity: should.
What: the tab row is homogeneous and only the chosen tab carries its close
button, so at 9 tabs the chosen one reads "H..." while the others still say
"Home"; at 30 tabs it is just "..." and the first tab is cut at the left
edge with no sign that more are hidden. Terminal's tab row has scroll arrows;
Files' has none.
Where: `kitefiles/tabstrip.py` (homogeneous `Gtk.Box`, external scroll).
Screenshots: `au4-f-tabs9.png`, `au4-f-tabs30.png`.
Fix: reserve the close button's room on every tab (show it on hover), give
the chosen tab a minimum label width, show scroll arrows or a fade at a cut
edge, and keep one behaviour for Files and Terminal.

**A4-7. Files: the "Type" column shows other things in Trash, search and
Computer.** Consistency. Severity: should.
What: in Trash the column headed "Type" says "From Home/Docs/sub"; in
search results it says "In Docs"; in Computer it says "1.0 TB free of
1.1 TB".
Where: `kitefiles/view.py:348` (one header for all views).
Screenshots: `au4-f-trash.png`, `au4-f-search-deep.png`,
`au4-f-computer.png`.
Fix: name the column per view: "Original location", "Folder", "Space".

**A4-8. Files: no Undo.** Flow. Severity: should.
What: Move to Trash, rename, move and copy cannot be undone with Ctrl+Z,
and no notice offers Undo after Delete. Windows does both.
Where: `kitefiles/window.py`, `kitefiles/jobs.py`.
Screenshot: `au4-f-after-delete.png`.
Fix: keep the last operation; Ctrl+Z reverses it (restore from Trash,
rename back, move back); a short notice "Moved to the Trash · Undo".

**A4-9. Files dialogs: no visible keyboard focus.** Keyboard and focus,
rule 18. Severity: should.
What: in the "already in sub" dialog, Tab moves focus but no button shows
a focus ring, so Return after Tab did an unseen action (it skipped the file).
Return alone correctly means Keep both.
Where: `kitefiles/dialogs.py`, `kite-ui.css` (button `:focus` in dialogs).
Screenshots: `au4-f-conflict.png`, `au4-f-conflict-tab.png`.
Fix: the same 2 px accent focus ring the Settings page controls show
(`au4-s125-battery.png`).

**A4-10. Dialogs look different in every app.** Rule 18. Severity: should.
What: the Wi-Fi password dialog in Settings has no title bar, a
left-aligned title over a centred line and two full-width buttons; Files'
conflict dialog has an empty title strip in a lighter grey with only a
close button and four centred buttons; Files' archive dialog has a titled
strip ("Archive") and centred buttons. Windows 11 uses one pattern: title
and text left-aligned, buttons right-aligned in a footer band.
Where: `kitesettings/pages/network.py` (password dialog), `kitefiles/dialogs.py`,
`kitefiles/archive.py`; shared parts belong in `kiteui.py`.
Screenshots: `au4-s-wifi-pw.png`, `au4-f-conflict.png`,
`au4-f-archive-contents.png`.
Fix: one `kiteui` dialog (8 px corners, no title strip, title left, primary
button right) used everywhere.

**A4-11. Settings > About: "Check for updates" opens a terminal.** Flow,
rule 18. Severity: should.
What: the button opens a Terminal window titled "bash" that prints "KiteOS
is up to date (latest release v1.5.16). Press Enter to close this window."
App Centre > Updates already shows the same KiteOS update as a proper card.
Where: `kitesettings/pages/about.py`.
Screenshot: `au4-s-firmware-result.png` (taken by mistake on About: it
shows the terminal), `au4-ac-updates.png`.
Fix: open App Centre on its Updates page (`kite-app-centre --updates`) or
show the result in the About card.

**A4-12. No way to change your password.** Flow, better than Windows.
Severity: should.
What: neither Your account nor Sign-in options offers "Change password";
Settings search for "pass" finds Wi-Fi and lock settings only.
Where: `kitesettings/pages/users.py`, `kitesettings/pages/signin.py`.
Screenshots: `au4-s-users.png`, `au4-s-signin.png`,
`au4-s-search-keys.png`.
Fix: a "Password: Change" row (current, new, repeat; `passwd` through PAM
or AccountsService `SetPassword`).

**A4-13. Network: no hidden network, no VPN, no flight mode.** Flow.
Severity: should.
What: the page lists networks in range only; a hidden SSID cannot be
joined, and VPN connections cannot be seen or switched.
Where: `kitesettings/pages/network.py`.
Screenshot: `au4-s-network-bottom.png`.
Fix: a "Hidden network" row at the end of the list (name, security,
password); a VPN section listing NM's VPN connections with on/off.

**A4-14. Date and time: "5:29 PM" while 24-hour clock is on.**
Consistency. Severity: should.
What: the Current time row was drawn in 12-hour form with the 24-hour
switch on (the taskbar said 17:29); the row only redraws on the minute.
Where: `kitesettings/pages/datetime.py:101` (first paint before the switch
is set).
Screenshot: `au4-s-datetime.png`.
Fix: draw the time after `set_quietly()` and again on every switch change.

**A4-15. Drivers: the missing-list state repeats itself and names a button
that is not there.** States, wording. Severity: should.
What: the card says "Plug in the KiteOS USB stick and press "Check again""
and the line under it says it again ("...run this again"); the note then
says to press "Install what is missing", which this state does not show.
The window puts "Check again" under the text; the Settings page puts it
beside the text.
Where: `kitesettings/pages/drivers.py`, `/usr/sbin/kite-drivers --window`.
Screenshots: `au4-s-drivers.png`, `au4-dr-1.png`.
Fix: one line per state; show the install hint only with the install
button; one layout for page and window.

**A4-16. Text Editor: search matches are pure yellow.** Colour from the
theme. Severity: should.
What: GtkSourceView's classic scheme paints every match #ffff00, the one
fixed loud colour in the desktop.
Where: `/usr/lib/kite/apps/kite-text` (style scheme).
Screenshot: `au4-e-find.png`.
Fix: ship a small KiteOS style scheme with `search-match` as a light accent
tint (or `alpha(@theme_selected_bg_color, 0.25)`), current line as now.

**A4-17. Terminal's tabs are a second row; Files' are in the title bar.**
Rules 1 and 18. Severity: should.
What: Terminal adds a 40 px tab row under its 36 px header (76 px of
chrome), its "+" sits at the far left of the header, and its tabs have scroll
arrows; Files (and Windows Terminal) put the tabs in the title bar with "+"
after the last tab.
Where: `/usr/lib/kite/apps/kite-terminal`.
Screenshots: `au4-t-11tabs.png`, `au4-f-tabs9.png`.
Fix: reuse Files' tab strip (after A4-6) in Terminal's header.

**A4-18. Settings side-bar icons: mixed weights and an odd Drivers icon.**
Rule 8. Severity: should.
What: Sound, Battery and Keyboard are filled and heavy; the rest are thin
outlines. Drivers uses `applications-engineering-symbolic`, which draws a
drafting compass; Firmware reuses the update arrow.
Where: `kitesettings/pages/*.py` (`icon =`), KiteOS icon theme symbolic set.
Screenshot: `au4-crop-sidebar.png` (zoomed from `au4-s-drivers.png`).
Fix: outline versions of the three heavy icons; Drivers: a chip with a
cog or a puzzle piece; Firmware: a chip with an arrow.

**A4-19. Settings search: "Nothing found" sits at the bottom of the side
bar.** States. Severity: should.
What: with no match the side bar is empty and the message is about 600 px
below the field, out of the eye's way.
Where: `kitesettings/app.py`, `kitesettings/search.py`.
Screenshot: `au4-s-search-none.png`.
Fix: show it directly under the search field.

**A4-20. Calculator: a 40-digit number runs off the display.** Rule 3b.
Severity: should.
What: the expression scrolls left and is clipped, with a broken dashed mark
at the left edge; the text never shrinks. The result keeps 9 significant
digits ("1.23456789E+49") while the preview line showed 12, and the result
is shown twice (big and as "= ..." under it).
Where: `/usr/lib/kite/apps/kite-calc`, `kiteapps/calcparse.py`.
Screenshots: `au4-c-40.png`, `au4-c-result.png`, `au4-c-div0.png`.
Fix: shrink the font step by step down to about 60 %, then scroll with a
fade at the cut edge; compute with `decimal` (32 digits, as Windows); after
"=" show the expression small and the result big.

**A4-21. Files: a CJK name in Icons view is not cut at three lines.**
Rule 3b. Severity: should.
What: every long name is ellipsized to three lines except the Chinese one,
which takes six.
Where: `kitefiles/view.py` (icon view label).
Screenshot: `au4-f-long.png`.
Fix: set `lines = 3` with `ellipsize = MIDDLE` on the label (Pango
`set_lines`), not a character count.

**A4-22. Files: no "Open in Terminal".** Flow, regression from Thunar's
"Open Terminal Here". Severity: should (the regression reviewer may rank it
higher).
What: the background menu has Sort by, View, Refresh, Paste, New, Open
with, Select all, Add to bookmarks, Properties; no terminal.
Where: `kitefiles/window.py` (background menu).
Screenshot: `au4-f-menu-bg.png`.
Fix: "Open in Terminal" (`kite-terminal --working-directory`), as Windows
11 has.

### Nice

**A4-23. Drop-downs have different widths on one page.** Rule 18.
Apps: "Images" wider than "Files" and "Text Editor"; Appearance: "Icons"
wider than "Text size"; Keyboard: Layout is a compact button, Variant a
330 px drop-down in the same card. `kitesettings/widgets.py`.
`au4-s-apps.png`, `au4-s-appearance-bottom.png`, `au4-s-keyboard.png`.
Fix: one width for every drop-down in a card (comes with A4-1).

**A4-24. Unselected parts of segmented controls read as disabled.**
Rule 11. Battery saver / Balanced / Best performance, Centre / Left,
Automatic / Chromebook / Standard: the unselected words are the muted grey
(4.6:1) next to a bold chosen part. `kite-ui.css`. `au4-s-battery.png`,
`au4-s-keyboard.png`. Fix: normal text colour, chosen part bold on white.

**A4-25. Uppercase labels in some apps.** Rule 18. Files' conflict
dialog ("ALREADY THERE", "COPYING IN") and Terminal's menu ("TEXT SIZE",
"COLOURS") use capitals; Settings' section labels are sentence case.
`kitefiles/dialogs.py`, `kite-terminal`. `au4-f-conflict.png`,
`au4-t-menu.png`. Fix: sentence case, the muted section style.

**A4-26. Conflict dialog wording.** "notes.txt · clash 1" reads like
code. `kitefiles/dialogs.py`. `au4-f-conflict.png`. Fix: "1 of 3 files
with the same name" (or nothing for one file).

**A4-27. Files menus: no icons, no shortcuts.** The file menu is 14 text
items with an empty icon gutter. Windows 11 puts Cut, Copy, Rename, Share,
Delete as an icon row at the top and shows shortcuts.
`kitefiles/window.py`. `au4-f-menu-file.png`. Fix: icon row for the five
common actions; shortcuts on the right.

**A4-28. Files: Arabic name shows its extension first.** "txt.تقرير…" in
list view. `kitefiles/view.py`. `au4-f-long-list.png`. Fix: wrap the name
in a first-strong isolate (U+2068 ... U+2069) or set the cell's direction
LTR for the extension part.

**A4-29. Files: Computer view is a plain list.** No capacity bar, Desktop
listed but not Home. `kitefiles/places.py`. `au4-f-computer.png`. Fix:
tiles with a used-space bar for drives, the person's folders above them.

**A4-30. Files: archive contents list is bare.** Names only, no sizes,
icons or folders. `kitefiles/archive.py`. `au4-f-archive-contents.png`.

**A4-31. Files: 5,000 files.** First rows show within 0.7 s, End and Select
all work; the status line says "Loading..." for 4 to 8 s after the list
looks finished (rig speed, software GL; recheck on the Chromebook).
`au4-f-5000-07.png`, `au4-f-5000-all.png`.

**A4-32. Screenshot: the window jumps after a capture, and "Save as..." is a
flat text button.** The window moves about 60 px up and grows; "Save as..."
has no fill beside three filled buttons, so it reads as a label.
`kite-screenshot-app`. `au4-sc-1.png`, `au4-sc-after.png`. Fix: keep the
window's top left fixed; give "Save as..." the normal button fill.

**A4-33. Task Manager: opening the page names widens the window.** 720 to
742 px, and the search field moves. The Start-up apps icon is a gear (reads
as Settings). `/usr/bin/kite-tasks`. `au4-tm-perf.png`, `au4-tm-startup.png`.
Fix: draw the open rail over the page or reserve its width; a rocket or
power-on icon for Start-up apps.

**A4-34. Settings pages keep their old scroll position.** Network opened
from search showed the bottom of the page with the title off screen.
`kitesettings/app.py`. `au4-s-search-enter.png`. Fix: scroll to the top
unless the search jumped to a section.

**A4-35. Sign-in options: two cards for two rows.** Every other page
puts related rows in one card. `kitesettings/pages/signin.py`.
`au4-s-signin.png`.

**A4-36. Your account: no picture is an empty grey disc.** No initial and
no person glyph. `kitesettings/pages/users.py`. `au4-s-users.png`. Fix:
the first letter on an accent-tinted disc, as Windows 11.

**A4-37. Wi-Fi password: no "show password" eye.** `pages/network.py`.
`au4-s-wifi-pw.png`.

**A4-38. Firmware: updatable devices get a grey tick before any check.**
It reads as "up to date". `kitesettings/pages/firmware.py`.
`au4-s-firmware.png`. Fix: a device icon (chip, drive, dock); the tick only
after a check found nothing.

**A4-39. Smaller wording and naming points.** Battery page is still called
"Battery" on a computer without one (rename to "Power", Windows does);
App Centre keeps the title "Home" over search results and says "133 results
... (the first 300 ...)"; "Show a drive's files when it is mounted" uses
"mounted"; Terminal text touches the window edge (no inner padding,
Windows Terminal has 8 px). `pages/battery.py`, App Centre,
`pages/apps.py`, `kite-terminal`. `au4-s-nobattery.png`, `au4-ac-search.png`,
`au4-s-apps-bottom.png`, `au4-t-menu.png`.

### Looked at, no finding

Graphics page with two chips and a long app list (`au4-s-graphics.png`),
Firmware check and "Updates are available" (`au4-s-firmware-busy.png`,
`au4-s-firmware-result.png`), Bluetooth with 20 devices and long names
(`au4-s-bluetooth.png`), 16 Wi-Fi networks (`au4-s-network-many.png`),
Display with one refresh rate shown as plain text (rule 11 kept,
`au4-s-display.png`), Mouse and touchpad empty state (`au4-s-touchpad.png`),
Settings search with real keys and Enter (`au4-s-search-keys.png`), text
scale 1.25 on Battery, Keyboard, Apps (`au4-s125-*.png`), Files copy with a
conflict and Keep both by Return (`au4-f-conflict-return.png`, makes
"notes (2).txt"), Trash banner (`au4-f-trash.png`), shallow then deep search
(`au4-f-search.png`, `au4-f-search-deep.png`), preview pane
(`au4-f-preview.png`), archive menu (`au4-f-menu2.png`), Files at 1.25
(`au4-f125-docs.png`), Image Viewer with 12 pictures (`au4-i-1.png`),
Calculator divide by 0 (`au4-c-div0.png`), Screenshot whole screen
(`au4-sc-after.png`), Task Manager Processes and Performance
(`au4-tm-1.png`, `au4-tm-perf.png`), App Centre Home, search, Updates
(`au4-ac-*.png`). Contrast of muted text measured on the screenshots:
4.5 to 4.8 : 1 (passes AA, the 9 pt notes are at the edge, 4.49 : 1).
Disabled toolbar icons 2.25 : 1, correct for disabled.

Not judged (rig artefacts): About shows "Debian GNU/Linux 13" and "No KiteOS
packages" (files copied by `rig-sync`, not installed); with Wi-Fi off the
connection details stay (the NM stand-in keeps its IP config); the no-battery
check is partial because the fake sysfs still has BAT0.

## Better than Windows 11

- Graphics: one page that says which chip runs what, with a per-app list
  and the Battery saver rule spelt out; Windows hides this in Display >
  Graphics.
- Firmware: maker updates inside Settings, checked only on request (no
  background wake on battery); Windows leaves it to Windows Update or the
  maker's tool.
- Battery: the measured cost of a night's sleep, and "What the power modes
  do" in plain words.
- Settings search finds sections inside pages ("Wi-Fi networks · Network",
  "Lock the screen after · Battery"), not only page names.
- Files' conflict dialog compares both copies and says "Same size and date:
  most likely the same file"; Return keeps both, the safe choice.
- Files' Trash view shows where each item came from, with Restore all and
  Empty Trash in a banner; tar.gz and zip open and extract in place.
- Files' search says what Enter will do ("look in the folders inside this
  one too"), so a deep search is never started by accident.
- Calculator shows the result while you type and says "Cannot divide by 0"
  in place, without clearing what was typed.
- Task Manager has a Battery graph and colours busy cells, in a window that
  opens at a size the Chromebook can show.
- Text Editor counts matches ("1 of 2000").

## Could be better than Windows 11 (and today is not as good)

- Keyboard in Settings (A4-3): Windows moves between side bar and page with
  one Tab.
- Undo in Files (A4-8), Open in Terminal (A4-22), tab handling (A4-6).
- Password change, hidden network, VPN, flight mode (A4-12, A4-13).
- One dialog pattern for all apps (A4-10) and one tab strip (A4-17).
- A manual accent colour choice beside "from the wallpaper" (Windows offers
  both; KiteOS only follows the wallpaper).
- Screenshots saved automatically to Pictures/Screenshots with a notice, as
  Windows' Snipping Tool does; KiteOS asks first ("not saved yet").
- Settings: "Sleep after" and "When I close the lid" choices on the Battery
  page (Windows has both; KiteOS only has screen off and lock).
- Task Manager: Apps and Background processes as two groups (Windows),
  instead of one alphabetical list of daemons.
