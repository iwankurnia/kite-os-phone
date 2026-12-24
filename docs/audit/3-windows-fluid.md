# Audit 3B: windows, Task view, Alt+Tab, previews, and the fluid check

Reviewer B (step 3), step 4 (fluid) and the window parts of step 3b, 2026-12-02.
Rig container `kite2-au3` (port 6103) at 1366 x 768, kite-wayfire-plugins 0.4.0
built from the branch and installed, packages synced with `rig-sync`. Screenshots
are `tests/rig/out/au3-*.png` (not in git). Reviewed, not fixed.

**The rig draws with software OpenGL (llvmpipe) on a fast host.** It proves
behaviour, layout and whether something runs while idle. It cannot prove real
smoothness, real frame times or battery use: those need the Chromebook (and the
Yoga) themselves.

Counts: **3 blockers, 14 shoulds, 6 nices.**

## Findings, ranked

| Id | Checklist rule | Sev. | What | Where | Screenshot | Proposed fix |
|---|---|---|---|---|---|---|
| A3-1 | 16 hover previews; flow | blocker | The hover pop-up takes the pointer over its whole shadow margin (34 px round the card), which covers the top of the taskbar. While it is up, a click on a neighbouring taskbar button at the button's upper half is eaten (clicked Calculator at y = 745: focus stayed on Files), and moving along the bar does not switch the pop-up to the next app (it stayed on Terminal's 9 windows with the pointer on Files). Only the bottom 6 px strip of the bar works. | `compositor/kite-wayfire/src/kite-peek.cpp` (`node->bbox` = `box` incl. `SHADOW`, no `accepts`); `kite-preview.hpp` `card_node_t::find_node_at` | au3-peek-files, au3-peek-shadow-steal | Set `node->accepts = [this] (wf::pointf_t p) { return card & p; }` (and the same in kite-switcher), so only the card itself takes the pointer. |
| A3-2 | 2b regression (three-finger gestures); 15 | blocker | Sideways three-finger swipe is off by one. kite-gestures sends `h-begin` and at once `h-next`/`h-prev` for the first window; gestures.py maps `h-begin` to `kite-switcher/next` too. Traced through IPC: right swipe opens on index 1 then moves to 2 (skips the previous window); a short left swipe ends on index 0 = the current window (does nothing); with two windows a short right swipe also does nothing. | `packages/kite-shell/usr/lib/kite/shell/kiteshell/gestures.py` (`SWITCHER`), `usr/lib/kite/desktop/kite-gestures` | au3-swipe-side | Do not move on `h-begin`: open on the first `h-next` (`next`, lands on the previous window) or `h-prev` (`prev`, lands on the oldest), or add `kite-switcher/open` that opens without moving. Add a test for begin+next and begin+prev. |
| A3-3 | fluid (step 4) | blocker | Files opening a 5,000-file folder freezes its main loop for up to **3.75 s** at a time (stalls 0.28, 0.55, 0.86, 1.17, 2.3, 3.75 s, growing), 26 s of CPU in the rig for one open. The pattern fits Gtk.IconView re-laying out on every batch appended while it is attached to the model. (Files is reviewer D's area; reported here as the fluid measurement.) | `packages/kite-shell/usr/lib/kite/apps/kitefiles/view.py` (`_set_models()` before `fill()` appends in `BATCH`es) | au3-files-5000 | Fill the ListStore while detached (set the models once it is full, or swap in a filled store), turn off the sort column during the fill, and give the view a fixed item width; re-measure. |
| A3-4 | flow; Escape | should | In Task view, type a search that matches nothing, Escape (clears) and Escape (closes): **the focused window changes** (Folder 3 → "Untitled", raised). Escape to clear restarts scale, and scale focuses its own current window when it turns off. Plain Escape without a search keeps focus (checked). | `kiteshell/taskview.py` `on_search_key` (`start_chain("restart")`) | au3-taskview-esc1 | Remember the focused view id when Task view opens and focus it again after a restart and on close by Escape (`window-rules/focus-view`). |
| A3-5 | 14; fit; overflow | should | The search field grows with the query up to the full screen width (covers the desktop icons) and ellipsises the **end**, so what was just typed is hidden. | `taskview.py` `build()` (`pill.set_size_request(360, -1)`, label `EllipsizeMode.END`) | au3-taskview-search-long, au3-taskview-search-xlong | Fixed width (360 to 480 px: `set_width_chars`/`max_width_chars` on the label), `EllipsizeMode.START`. |
| A3-6 | 14; overflow (40 windows) | should | Task view with 40 windows: pictures about 60 px, pill labels cut to 1 to 3 letters ("D...", "Fol...", "I...") and covering most of each picture, so windows cannot be told apart; no hover look. | `kite-scale-titles.cpp` `measure()` (label width = picture width − 32); `wayfire.ini` `[scale] spacing = 32`, `outer_margin = 128` | au3-taskview-40 | Let a label be at least ~140 px (overlapping neighbours' gaps), or show the full title of the window under the pointer / selected; smaller spacing when there are many windows. |
| A3-7 | keyboard and focus | should | Task view cannot be driven by keys beyond typing: arrow keys do nothing (the search field holds the keyboard and drops them), Enter opens only the first match, and scale's selection has no visible ring (`inactive_alpha = 1.0`). Windows 11: arrows move a focus ring. | `taskview.py` `on_search_key`; `kite-scale-titles.cpp` | au3-tv-arrows | Arrow keys move a selection drawn by kite-scale-titles (accent ring), Enter opens it; Tab to the desktop strip. |
| A3-8 | 15, 16; overflow | should | Titles become unreadable with many windows and give no way to read them in full: Alt+Tab with 40 windows cuts titles to ~10 characters (ten "Document nu..."), hover previews of 9 terminals all read "kite@kite-rig: ..." (the differing end is cut). No tooltip, no hover, no full title anywhere. | `kite-switcher.cpp` `draw_base`; `kite-peek.cpp` `draw_base`; `kite-preview.hpp` `text_layout` (`PANGO_ELLIPSIZE_END`) | au3-alttab-40, au3-peek-terminal | Better than Windows: one line under the Alt+Tab card with the selected window's full title; middle ellipsis for titles in both cards. |
| A3-9 | 15; consistency | should | The Alt+Tab card is 95 % opaque without blur: titles of the windows behind show through it (the Brave URL and a file name are readable across the top row). | `kite-switcher.cpp` (`card_color` alpha; README "Not done") | au3-alttab-12 | Make the card opaque (or draw a blurred copy; opaque costs nothing). |
| A3-10 | 15; flow | should | Minimised windows: in Alt+Tab the preview is a dark grey slab (no picture), and a window just minimised is the **first** Alt+Tab target, so a quick Alt+Tab brings back what you just minimised. Windows 11 sends a minimised window to the back of the order. | `kite-switcher.cpp` `collect()` (sorted by focus time only), `kite-preview.hpp` (minimised surfaces) | au3-alttab-minimised | Sort minimised windows after the others; show the last picture (take a snapshot at minimise) or the app icon on a light tile. |
| A3-11 | colour ("never a fixed blue"); one design | should | Fixed colours: Alt+Tab's frame is `#1A73E8` and nothing ever sets `kite-switcher/accent_color` from the accent (grep: no writer); the move snap preview is `#1A73E8`; the cards and kite-decor bars are fixed light greys, so a dark variant cannot follow. | `wayfire.ini` `[kite-switcher]`, `[move]`, `[kite-decor]`; no caller in `kiteshell/` or `kite-accent` | au3-alttab-12 | After an accent change, `kite-shell-config set kite-switcher accent_color <accent>` (and `[move] preview_base_*`); read the window colours from the theme the same way. |
| A3-12 | accessibility (text scale 1.25) | should | Everything the compositor writes (Alt+Tab, hover previews, Task view labels, kite-decor titles) stays Inter 10 at text scale 1.25; the shell's own text grows. | `wayfire.ini` `font = Inter 10` in four sections | au3-alttab-scale125, au3-taskview-scale125 | `kite-shell-config` scales those font sizes by `org.gnome.desktop.interface text-scaling-factor` and rebuilds on change. |
| A3-13 | states (mixed scripts) | should | No CJK font: Chinese window titles show as boxes in Alt+Tab, Task view, the hover previews and in the apps themselves. Arabic renders (DejaVu). | `live/config/package-lists/*` (fonts: dejavu-core, roboto, inter, jetbrains-mono, noto-color-emoji) | au3-alttab-12, au3-peek-files3 | Add a CJK font: `fonts-noto-cjk` (complete, large) or `fonts-wqy-microhei` (about 5 MB). Owner to choose the size. |
| A3-14 | 16; overflow | should | Hover previews of more than about 18 windows of one app run off the right edge: the shrink loop stops at 35 % and the x clamp lets a too-wide card start at 8 px and continue past the edge. Found by reading the code; 9 and 12 windows fitted. | `kite-peek.cpp` `layout()` | (code) | When it still does not fit, wrap into a second row or switch to a list of titles. |
| A3-15 | 14; tooltips; overflow | should | Desktop strip: names cut at 16 characters with no tooltip; tooltips never appear on the strip at all ("Close desktop" did not show after 2.5 s); the close × stays up after the pointer leaves the strip quickly; at text scale 1.25 cards with long names grow wider than the others, and each different width clears the wallpaper cache (`pictures.clear()`), re-decoding the JPEG on redraws. | `taskview.py` `Card`, `wallpaper()` | au3-tv-renamed, au3-tv-close-tooltip2, au3-tv-name-hover, au3-taskview-scale125 | Tie the name's width to the picture (ellipsise inside it), set the full name as tooltip and find why tooltips fail on the OVERLAY strip, hide × on the strip window's leave, cache per size without clearing. |
| A3-16 | 18 one design; 13 | should | Title placement differs: kite-decor puts titles on the left (as Windows 11), our apps' header bars and GTK's fallback bar centre them (Settings, Text Editor, Calculator, plain GTK windows). | `kite-decor.cpp`; `/usr/lib/kite/ui/kiteui.py` header bar | au3-decor-foot, au3-settings-battery | Pick one for every bar (Windows 11: left) and apply to kiteui and kite-decor. Owner's call. |
| A3-17 | 12 title bar reachable | should | Once, an oversize window (foot `-W 400x120`, 2402 x 1593) opened unfitted at (0, 0) with its caption buttons off the screen and its bottom under the taskbar. Not reproduced in four more tries (fitted to 1364 x 722 each time): intermittent. | `kite-place.cpp` (`fit_new_windows`, `guard`: no second fit when the app's answer overrides the first) | au3-place-bigfoot | In `guard`, refit a floating window that is still larger than the work area after the fit's answer (once more), not only move it. |
| A3-18 | motion (150 ms) | nice | Durations above the "150 ms or less" of "Rules for every part": open 180, Task view 180, desktop slide 180, snap 200, minimise 220 (the audit section allows up to 220). `reduce_motion` exists but nothing turns it on in Battery saver. | `wayfire.ini` `[kite-animate]`, `[scale]`, `[vswitch]`, `[grid]` | au3-anim-*-mid | Owner decides 150 vs 180; wire `reduce_motion` to `/run/kite/power` = `saving`. |
| A3-19 | 12; flow | nice | `[place] mode = center` puts new windows of one size exactly on top of each other (ten Files windows looked like one). Windows 11 cascades. | `wayfire.ini` `[place]`; `kite-place.cpp` | au3-desk-40 | Cascade (`mode = cascade`) or offset by 24 px in kite-place when the same rectangle is taken. |
| A3-20 | 8 icons; alignment | nice | In Alt+Tab and the previews an app without an icon gets none, so its title starts 24 px further left than the others in the column. (The taskbar shows an empty square for such apps: reviewer A.) | `kite-preview.hpp` `draw_icon` | au3-alttab-12 | Fall back to the theme's generic application icon. |
| A3-21 | motion; cost | nice | The cards' fades are linear while windows use the decelerate curve; kite-peek redraws the whole card texture, including two CPU box blurs of the shadow (~1,400 x 250 px), at every hover change. | `kite-preview.hpp` `fade_t`, `card_shadow`; `kite-peek.cpp` `update_hover` | (code) | Use `windows_decelerate` in `fade_t`; draw the shadow into its own texture once per layout. |
| A3-22 | states | nice | A ninth `desktop-new` (Ctrl+Super+D) does nothing, without a word; a desktop name stops at 40 characters, cut mid-word in the switch pop-up. | `kiteshell/desktops.py` (`MAX_DESKTOPS`), `taskview.py` | au3-desk-osd-long2 | A short note (OSD "8 desktops at most"); fine otherwise. |
| A3-23 | battery (docs) | nice | The shell keeps three compositor sockets open (Task view's watch, gestures' watch, the taskbar's kite-peek watch), not "one compositor watch" as the docstrings say. All silent while idle (measured), so the cost is nil; only the wording. | `kiteshell/taskview.py`, `gestures.py`, `taskbar.py` | — | Share one `wf.Watch` or fix the docstrings. |

### Checked and fine

- Alt+Tab with 1, 12 and 40 windows: one card, wraps, shrinks, centred, last row
  centred, nothing off screen (au3-alttab-1, -12, -40); tiny and tall windows
  fitted to their shape; quick Alt+Tab switches without showing the card.
- Hover previews with 9 and 12 windows of one app fit and shrink together;
  resting on a tile peeks, and everything comes back (au3-peek-hover).
- Task view search by typing filters live; "No matches" note; the desktop strip
  with 8 desktops fits at 1366 px; rename in place by right-click
  (au3-tv-renamed); the desktop name pop-up on Ctrl+Super+Left/Right
  (au3-desk-osd-long); swipe up / down open and close Task view through D-Bus.
- Window animations seen mid-way at 1.5 s: open zooms from 92 % with a fade,
  minimise flies to the app's own taskbar button, restore comes back from it,
  close fades in place (au3-anim-open-mid, -min-mid, -restore-mid, -close-mid).
- kite-decor: 32 px light bar, 46 px caption buttons, close turns red with a
  rounded top-right corner, long titles ellipsised (au3-decor-foot,
  au3-decor-close-hover-crop). kite-place fitted oversize foot and GTK windows
  on desktop 1 and desktop 2.

### Better than Windows 11 already

Typing in Task view searches at once; desktops renamed in place on the strip;
peek shows a minimised window without restoring it; the compositor costs
nothing at all while idle (below).

## Fluid measurements (rig: llvmpipe, fast host; not the Chromebook)

**Idle, nothing on screen, 60 s** (`/proc/PID/task/*/status` context switches,
`/proc/PID/stat` CPU):

| Process | Wake-ups in 60 s | CPU |
|---|---|---|
| wayfire (main thread) | 2 (the clock's minute redraw); its llvmpipe threads 2 to 3 each for that one frame | 0.00 s |
| kite-shell | 2 (the clock's minute) | 0.00 s |
| Xwayland, swayidle, dbus-daemon, wayvnc | 0 | 0.00 s |

So "battery first" holds in the rig: one wake a minute for the clock and
nothing else. (Xwayland is resident from the start, 64 MB RSS in the rig, with
no X11 client; worth a look for the 4 GB Chromebook, but it does not wake.)

**Frame bursts** (how long the compositor's main thread stays busy after an
action; it always went quiet again, nothing kept animating):

| Action | Busy span | Note |
|---|---|---|
| Open a window (Text Editor) | ~280 ms | 180 ms animation + the app's first frames |
| Minimise | ~250 ms | 220 ms animation |
| Restore | seen mid-way, ends | |
| Close | 150 ms animation | |
| Alt+Tab, quick tap | ~340 ms | focus change and taskbar update; no card |
| Alt+Tab, held 0.8 s | bursts while the card fades in and out (100 ms each), quiet while held still | |
| Task view open / close | ~265 / ~330 ms | 180 ms scale |
| Start open / close | ~345 / ~210 ms | |
| Desktop switch | ~240 ms (+ a short burst before) | 180 ms slide |

**Main-loop stalls** (an `org.gtk.Actions.List` call every 5 ms to the app's
own main loop; longest wait):

| Action | Longest stall |
|---|---|
| Start, first open after login | 20 ms |
| Start, search typed | 10 ms |
| Task view first open (empty desktop) / with windows | 16 / 52 ms |
| Task view typing, Escape | 12 / 14 ms |
| Desktop switch | 16 ms |
| Hover preview first show | 11 ms |
| Quick settings, calendar | 21 / 19 ms |
| Settings, every page (13), first visit | 6 to 46 ms (Battery 46 ms) |
| **Files, a 5,000-file folder** | **3,753 ms** (A3-3) |

## Not verified

Real frame times, judder and battery cost (device only); X11 apps' title bars
from kite-decor (no X11 app in the rig); dragging and resizing by the bar
(no press-and-hold pointer tool); a real touchpad (swipes were sent over
D-Bus); a second monitor; tooltips with very long text in my area exist only on
the taskbar's pinned buttons (A's), as running buttons show previews instead.
