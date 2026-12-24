# Work package A: the shell process, panel, taskbar, tray, clock, quick settings, wallpaper

Container `kite2-a`, port 6082, screenshot prefix `a-`. Read `CLAUDE.md` and all
of `docs/DESKTOP2.md` first; its "Rules for an agent working on a package" bind
you.

Your files, all under `packages/kite-shell/`: `usr/lib/kite/shell/kite-shell`,
`usr/lib/kite/shell/kiteshell/{__init__,app,panel,taskbar,tray,clock,quick,wallpaper,popup}.py`,
`usr/share/kite/shell/shell.css`, `usr/bin/kite-shell-action`, plus
`tests/shell/test_panel_*.py`. In `kiteshell/` and NOT yours: `wf.py`
(compositor IPC: `wf.call("scale/toggle")`, `wf.views()`, `wf.Watch`),
`gestures.py`, `drives.py` (main session); `media.py`, `osd.py`, `notify.py`,
`start.py` (package B).

Build, in this order so the session has a wallpaper and a bar early:

1. `kite-shell` (executable Python): `Gtk.Application` id `org.kiteos.Shell`
   (object path `/org/kiteos/Shell`), single instance; adds
   `/usr/lib/kite/shell` to `sys.path`; loads `/usr/share/kite/shell/shell.css`,
   then `notify.css` and `start.css` when present, at application priority;
   calls `start(app)` of the `kiteshell` modules `wallpaper`, `panel`, `notify`,
   `osd`, `start`, `gestures`, `drives`, each inside try/except (one log line,
   carry on: a missing or broken module must never take the shell down). Clean
   exit on SIGTERM, `--help`. Registers the GActions `quick-settings`,
   `calendar`, `close-popups`. `/usr/bin/kite-shell-action NAME` (sh):
   `gdbus call --session --dest org.kiteos.Shell --object-path /org/kiteos/Shell --method org.gtk.Actions.Activate NAME '[]' '{}'`.
2. `wallpaper.py`: a layer-shell BACKGROUND surface (namespace
   `kite-wallpaper`) on every monitor showing `~/.config/kite/desktop.json`'s
   `wallpaper` (default `/usr/share/backgrounds/kite/bloom.jpg`), scaled to
   cover; monitors added or removed are handled; a Gio file monitor re-reads
   desktop.json; after a change of wallpaper it runs
   `/usr/lib/kite/desktop/kite-accent` when that is executable (ignore
   failure).
3. `panel.py`: a 40 px bar at the bottom of the first monitor, namespace
   `kite-panel`, exclusive zone 40, a 1 px line along its top. Left: Start
   (icon `kite-start-symbolic`; activates the application's own `start` action
   when it exists, else runs `kite-start`), Task view
   (`kite-taskview-symbolic`; `wf.call("scale/toggle")`), then the taskbar.
   Right: tray, one quick-settings button showing the network, volume and
   battery icons, and the clock (time over date; opens the calendar).
4. `taskbar.py`: pinned apps plus running windows, grouped per app, through
   `gi.repository.Libxfce4windowing` (it speaks the compositor's
   foreign-toplevel protocol; the library stays although XFCE itself goes).
   Map a window's app id to its .desktop file (desktop id, then
   `StartupWMClass`, case-insensitively; Brave web-app windows have their own
   StartupWMClass). A small accent-coloured mark under running apps, longer
   for the focused one. Left click: start the app, or focus its window, or
   minimise it when it is already focused; with several windows show a small
   list of titles. Middle click: new window. Right click: New window, Pin or
   Unpin, Close. Pins in `~/.config/kite/taskbar.json`; first-run pins are
   those of `kite-install`, `brave-browser`, `onlyoffice-desktopeditors`,
   `kite-files`, `kite-terminal`, `kite-apps`, `kite-settings` that are
   installed (fall back to `thunar` and `xfce4-terminal` while ours are not
   there). No window previews (this compositor version gives clients no
   thumbnails).
5. `tray.py`: a StatusNotifierItem host (own `org.kde.StatusNotifierWatcher`
   on the session bus when nobody does): icon by name or pixmap, tooltip, left
   click `Activate`, right click the item's menu through `Dbusmenu`. Test with
   `nm-applet --indicator` and a tiny Python test item.
6. `clock.py`: wakes once a minute, on the minute. A calendar pop-up styled
   after the X11 desktop's (see the calendar rules in
   `packages/kite-desktop/usr/share/kite/layouts/desktop/.config/gtk-3.0/gtk.css`).
   12 or 24 h from GSettings `org.gnome.desktop.interface clock-format`.
7. `quick.py`: the quick-settings card: Wi-Fi tile (state, on/off, opens
   `kite-settings network`) through `gi.repository.NM`; Bluetooth tile only
   with an adapter (BlueZ on the system bus); volume slider with mute and
   brightness slider through `kiteshell.media` (API in DESKTOP2.md; hide them
   when the import fails); the power mode slider Batt / Bal / Pow (see how
   `packages/kite-desktop/usr/bin/kite-power-settings` reads `/run/kite/power`
   and sets the mode through `pkexec kite-power ...`, and do the same);
   battery percentage and time left through `UPowerGlib`, hidden without a
   battery; a Do not disturb tile when the application has a `do-not-disturb`
   action; buttons Settings (`kite-settings`), Lock (`kite-lock`) and a power
   menu (Sleep, Restart, Shut down, Sign out: systemctl/loginctl; sign out =
   `loginctl terminate-session "$XDG_SESSION_ID"`, falling back to ending the
   compositor).
8. `popup.py`: what your pop-ups share (namespace `kite-popup`): opens above
   the bar by its button, closes on Escape, on a click outside and when
   another pop-up opens; fade or small slide of 150 ms or less.

House rules that matter most here: everything by events (Libxfce4windowing,
NM, UPower and BlueZ signals, Gio monitors), no polling timers, pop-ups stop
listening when closed; no GdkX11, Wnck, xprop, xfconf; theme colours only (the
accent is `@theme_selected_bg_color`); the shapes of the design language
(pills and circles, 12 px cards); Inter; symbolic icons at 16 px in the bar,
app icons at 24 px. Keep data logic free of GTK where you can (pin storage,
app-id to .desktop matching, clock text, battery text, tray item parsing) and
test it with pytest.
