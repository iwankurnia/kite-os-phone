# Plan: taskbar smart hide, then a mac layout (2026-12-10)

Owner's requests on 2026-12-10, on the Chromebook (KiteOS 2.1.25): "I want the
taskbar hide intelligently rather than always", then "also I want mac os layout
with status bar and dock". Planned in one grill; shipped in two releases.

## Decisions (owner, 2026-12-10)

| # | Question | Decision |
|---|---|---|
| 1 | When does the bar get out of the way? | Only while a **maximised or full-screen** window is there (not "any window that covers it", which `overlap` already does) |
| 2 | Sequencing | **Smart hide first** as its own release; the mac layout follows and reuses its hide code for the dock |
| 3 | New mode or replace `overlap`? | **A fourth mode** beside `overlap` (kept as approved on 2026-12-02) |
| 4 | Touch reveal | **A bottom-edge swipe shows the hidden bar first**; with the bar up the swipe opens Task view, as now |
| 5 | Default | **Never** stays the default for new accounts and reset-desktop; only this laptop moves to the new mode |
| 6 | Choosing the mac layout | **Settings > Appearance, switched live**; Windows stays the default |
| 7 | Top bar's left end | **Logo menu + active app's name** with a small shell-made app menu; Start moves to the dock |
| 8 | Dock | **Floating, centred, rounded, no magnification** |
| 9 | Window buttons | **On the left in the mac layout**, if kite-decor and GTK allow (see below: they do) |
| 10 | Which window (after the first test build) | **The focused window**, in `maximized` and `overlap` alike: "when switch focus to maximize one, then it close again"; "same apply for window over" |

## Part 1: smart hide (kite-shell 2.1.21, KiteOS 2.1.26)

What exists: `kiteshell/autohide.py` modes `off`, `always` (`true`), `overlap`;
`panel.py` gives up the 40 px zone in every mode but `off`, and in `overlap`
listens to the compositor's window events (`COVER_EVENTS`, read 100 ms after
they settle). Settings has only an on/off switch.

### Behaviour of the new mode (`taskbar_autohide = maximized`)
- **Which windows count** (corrected after the first test build, decision 10):
  the focused window decides whether the bar shows; any window decides
  whether the bar keeps its place, so maximised windows do not resize at each
  change of focus. Counted: a mapped, not minimised app window on the bar's
  screen and current desktop that is full screen or maximised (`fullscreen`;
  maximised = `tiled-edges` 15 in `window-rules/list-views`, confirmed on
  this laptop).
- **Space:** with no such window the bar keeps its 40 px exclusive zone, so
  ordinary windows end above it exactly as with auto-hide off. When one
  appears the zone drops to 0, the bar slides away and Wayfire grows the
  maximised window into the freed room; when the last one goes the zone comes
  back and the bar slides up.
- **Bringing it back:** the pointer on the 2 px bottom strip (as now), the
  holds (pop-ups, Start, menus, Super+T, cards), or a finger (below). A
  revealed bar floats over the maximised window (zone stays 0), so the
  window does not resize each time the bar peeks.
- **Touch** (`gestures.py`, bottom edge `begin`): bar hidden → show it and
  hold it (`autohide.hold("touch", True)`); the hold ends 3 s after the last
  touch on the bar, or when a pop-up/Start/app opens from it. Bar up → Task
  view, as today. Applies to every hiding mode, not only the new one.

### Changes
- `autohide.py`: `parse_mode` knows `maximized` (also `maximised`,
  `fullscreen`); `fills(view, output)` beside `covers()`; `should_show()` and
  a new `zone(mode, filled)` take the filled state.
- `panel.py`: `apply_zone()` keeps 40 px in `maximized` mode while nothing
  fills the screen; the cover watch runs for `overlap` and `maximized`;
  `check_cover()` uses `fills()` in the new mode; a `reveal_by_touch()` for
  gestures.
- `gestures.py`: the bottom edge asks the panel first.
- `kitesettings/pages/appearance.py`: the switch becomes a dropdown, "Hide
  the taskbar": Never / Always / When a window covers it / When a window is
  maximised (values `false`, `true`, `overlap`, `maximized`).
- `kite-shell-config`: accepts the new value; reset-desktop still writes `false`.
- Tests (`tests/shell`): parse_mode, fills (maximised, full screen, tiled
  half, minimised, other desktop, other screen), zone, should_show; the
  gesture branch with a fake panel.
- Docs: `autohide.py` and `panel.py` docstrings, DESKTOP2.md's settings
  table, USING.md, a HANDOFF section, `docs/release-notes/2.1.26.md`.

**Battery:** nothing new runs. The window events are the ones `overlap`
already listens to (one IPC read 100 ms after a burst); the touch hold is a
single 3 s timer only after a touch reveal.

**Tried on:** this Chromebook (touch screen) with a test deb, `maximized`
set on this account; then `true`/`overlap` re-checked so they did not change.

## Part 2: the mac layout (kite-shell 2.2.0, KiteOS 2.2.0)

1. **Setting:** `kite-shell layout = windows | mac` in shell.ini; Settings >
   Appearance gets a Layout pill group (Windows / Mac) at the top of the
   taskbar card; the shell re-reads shell.ini already (`on_choices`) and
   swaps surfaces without a restart. reset-desktop puts `windows` back.
2. **Top bar** (`kiteshell/topbar.py`, layer-shell top, about 28 px,
   exclusive zone): left, the KiteOS logo menu (About KiteOS, Settings, App
   Centre, Sleep, Restart, Shut down, Lock, Sign out) and the focused app's
   name in bold with its menu (New window, Hide = minimise its windows,
   Quit = close them); right, the tray, the quick-settings pill and the
   clock with the bell, moved from the taskbar (same widgets, not copies).
   Real File/Edit menus are not possible on Wayland (GTK 3 apps and Brave
   export none). The top bar hides while the focused window is full screen.
3. **Dock** (the panel in a `dock` shape, `taskbar.py`'s app buttons
   reused): centred, floating 6 px above the bottom edge, 8 px corners,
   Start (as a Launchpad-style icon) first, pinned and running apps with
   dots, Task view last; no tray or clock. Exclusive zone = its height plus
   the gap. The four hide modes apply to the dock (same `autohide.py`).
4. **Pop-ups:** quick settings, the calendar and notification cards open
   from the top right under the top bar in the mac layout (`popup.py` and
   `notify.py` take the anchor edge from the layout); Start opens above the
   dock; the on-screen keyboard lifts the dock as it lifts the taskbar.
5. **Window buttons on the left:** kite-decor (`compositor/kite-wayfire/
   src/kite-decor.cpp`, KiteOS's own title bar, buttons laid out from the
   right in `button_at_index`) gets a `buttons_left` option: close,
   minimise, maximise from the left, the title after them; KiteOS Phone's
   Back/fit buttons move to the right end. GTK's own title bars follow
   `org.gnome.desktop.wm.preferences button-layout`
   (`close,minimize,maximize:`), set by the layout switch. Same KiteOS
   glyphs, mirrored; round traffic-light buttons only if asked. Brave's own
   title bar follows GTK only with its GTK theme; checked, not forced.
   Plug-ins are built with `build-compositor.yml` and tried after a
   sign-out/in (a new option on a running session can crash Wayfire).
6. **Tests:** layout parsing and switching, top-bar app name from focus
   events, pop-up anchor per layout, dock width/centring, kite-decor's
   button positions both ways (meson test).
7. **Docs:** DESKTOP2.md (layout section), USING.md with screenshots,
   HANDOFF, release notes 2.2.0.

**Battery:** a second layer surface; the app name follows `view-focused`
events (no polling); the clock's once-a-minute wake is unchanged (one
clock). RAM of the extra surface measured on this Chromebook (4 GB) before
release.

**Tried on:** this Chromebook at 1366 x 768 (touch), both layouts switched
back and forth live, then the Fujitsu.

## Assumptions (veto any)
- Code identifiers stay American (`maximized`), UI text British ("maximised").
- One test deb per part, tried on this Chromebook before any commit; no commit
  until the owner has seen the diff (commit gate).
- Part 1 is kite-shell only (no compositor change); Part 2 also needs
  plug-ins 0.5.23 (kite-decor).
- The dock uses the same four hide modes and the same default (Never).
- Start keeps its look; in the mac layout it opens above the dock.
- Keys (Super for Start, Super+Tab, Super+T) are the same in both layouts.

## Open questions (Part 2, ask before building it)
- The logo menu's exact list and whether "Sleep" means sleep or hibernate here.
- Whether the dock should show a separator between pinned and running-only apps.

## Part 2 dropped (owner, 2026-12-10)
The Mac layout was built and tried on the Chromebook through twelve test
packages (status bar and dock, frosted glass, Control Center, Apps view,
the "Sky" redesign, a softer pass), then dropped: "just drop mac os layout
completely, its hard to get it". Nothing of it was committed; KiteOS keeps
the Windows-style taskbar only. The work is kept outside the repo, on the
Chromebook, in ~/Downloads/kite-test/mac-layout-dropped-2026-12-10/
(`tracked.patch` for `git apply`, `new-files.tar.gz` for the six new files),
should it ever be picked up again.
