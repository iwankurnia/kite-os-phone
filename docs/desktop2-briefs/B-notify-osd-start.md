# Work package B: notifications, volume/brightness pop-up, media, Start, screenshot

Container `kite2-b`, port 6083, screenshot prefix `b-`. Read `CLAUDE.md` and all
of `docs/DESKTOP2.md` first (also "Direction, second round": Start is part of
the shell process); its "Rules for an agent working on a package" bind you.

Your files, all under `packages/kite-shell/`:
`usr/lib/kite/shell/kiteshell/{media,osd,notify,start}.py`,
`usr/share/kite/shell/{notify.css,start.css}`, `usr/bin/kite-start`,
`usr/lib/kite/shell/kite-screenshot`, plus `tests/shell/test_notify_*.py`,
`test_media_*.py`, `test_start_*.py`. The shell's main program `kite-shell`
(which calls `start(app)` of your modules and loads your CSS) belongs to
package A and may be missing or broken for a while: each module of yours must
also run alone (`cd /usr/lib/kite/shell && python3 -m kiteshell.notify`, with a
small Gtk.Application of its own that loads your CSS). Never edit their files.

1. `media.py`, exactly as DESKTOP2.md's contract says: `media.volume()` and
   `media.brightness()` return GObjects with `available`, `percent` (0-100),
   `muted`, `mic_muted`, `set_percent(n)`, `step(delta)`, `toggle_mute()`,
   `toggle_mic_mute()` and a `changed` signal. Volume through `pactl`
   (PipeWire's pulse server; one `pactl subscribe` process only while somebody
   is connected to `changed`). Brightness: read `/sys/class/backlight/*`, set
   with `brightnessctl`; not available without a backlight;
   `KITE_BACKLIGHT_DIR` points tests at a fake directory. Without a sound
   server `available` is False and nothing crashes (you may start `pipewire`,
   `wireplumber` and `pipewire-pulse` by hand in your container to test with a
   null sink).
2. `osd.py`: `start(app)` registers the GActions `volume-up`, `volume-down`,
   `volume-mute`, `mic-mute`, `brightness-up`, `brightness-down` (5 % steps,
   volume capped at 100) and shows a pop-up for 1.5 s: layer OVERLAY,
   namespace `kite-osd`, centred above the 40 px taskbar, a pill with icon,
   bar and number; it takes no input and no focus.
3. `notify.py`: the `org.freedesktop.Notifications` server (spec 1.2:
   `Notify`, `CloseNotification`, `GetCapabilities` = `body`, `body-markup`,
   `actions`, `icon-static`, `persistence`, `GetServerInformation`; signals
   `NotificationClosed`, `ActionInvoked`). Cards at the bottom right above the
   taskbar, newest lowest, three shown and the rest queued, namespace
   `kite-notify`; 5 s by default, urgency 2 stays; hovering pauses the timer;
   a click on the body invokes `default`; a close button; action buttons as
   pills; app icon, `image-path` and `image-data`; `replaces_id`; a stateful
   GAction `do-not-disturb` (critical ones still show); an in-memory history
   (newest 50) with `history()` and a `history-changed` signal. Slide or fade
   in within 150 ms. Test with `notify-send` (several at once, long text,
   markup, actions invoked with `gdbus`, replace, critical).
4. `start.py`: KiteOS Start inside the shell. Take
   `packages/kite-desktop/usr/lib/kite/desktop/kite-start` (1,250 lines; read
   "KiteOS Start replaces the Whisker menu" in docs/HANDOFF.md for how it
   works and why) as the source and turn it into the module: `start(app)`
   builds the drawer hidden and registers the GActions `start` (toggle) and
   `start-search` on the shell's application. No `GdkX11`, no own
   `Gtk.Application`. The drawer is a layer-shell surface (namespace
   `kite-start`, bottom-left: 8 px from the left edge, 8 px above the 40 px
   taskbar) with keyboard focus while open so typing searches at once; it
   closes on Escape, on a click outside and when it loses focus; folders open
   inside the drawer or as a second layer surface. Keep the `start.json`
   format, the icon cache, the `Gio.AppInfoMonitor`, recent apps,
   drag-to-arrange (if a piece of it cannot work on Wayland, degrade
   gracefully and say so). It animates its own opening (150 ms or less: a
   short slide up with a fade). Restyle it to the design language (pills,
   12 px cards, theme colours) in `start.css`. Apps it launches must not die
   with the shell (launch detached). The one-time Whisker migration goes.
   `/usr/bin/kite-start` (sh) becomes `exec kite-shell-action start` (and
   `--search` for `start-search`), with `--help`. `python3 -m kiteshell.start`
   runs it alone for testing.
5. `kite-screenshot` (sh): whole screen with `grim` to
   `~/Pictures/Screenshots/Screenshot YYYY-MM-DD HH-MM-SS.png`; `--area` picks
   a rectangle with `slurp`; the picture also goes to the clipboard
   (`wl-copy`), and a notification names the file.

House rules that matter most here: nothing polls; say in your report what
stays in memory and roughly how much (`ps -o rss`); theme colours only (accent
= `@theme_selected_bg_color`); GTK-free logic (notification store and queue,
markup cleaning, `pactl` parsing, Start's data code) is tested with pytest.
