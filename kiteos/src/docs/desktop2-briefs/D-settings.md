# Work package D: KiteOS Settings

Container `kite2-d`, port 6085, screenshot prefix `d-`. Read `CLAUDE.md` and all
of `docs/DESKTOP2.md` first; its "Rules for an agent working on a package" bind
you. The container has no systemd; a D-Bus system bus runs; NetworkManager,
BlueZ, UPower and AccountsService are installed but not running: use
`python3-dbusmock` templates (`networkmanager`, `bluez5`, `upower`,
`timedated`) on the system bus to give pages something to show, and say which
pages were only seen against mocks.

Your files, all under `packages/kite-shell/`:
`usr/lib/kite/shell/kite-settings`, `usr/lib/kite/shell/kitesettings/**`,
`usr/bin/kite-settings`, `usr/share/kite/shell/settings.css`,
`usr/share/applications/kite-settings.desktop`, plus
`tests/shell/test_settings_*.py`. (XFCE is being removed: this is THE Settings
app. kite-desktop ships a `kite-settings.desktop` at the same path today;
kite-shell replaces that package, so write yours there.)

**Use the shared toolkit** `/usr/lib/kite/ui/kiteui.py` and
`/usr/share/kite/ui/kite-ui.css` (worktree: `packages/kite-shell/usr/lib/kite/ui/`,
`usr/share/kite/ui/`; read both first): `kiteui.init("kite-settings")`,
`kiteui.Window`, `Card`, `Row`, `page_title`, `section_label`, `pill_button`,
`round_button`, `pill_group`, `search_entry`, `empty_state`, `banner`,
`confirm`, `ask_text`, `run_async`. You do not own those two files: if
something is missing or wrong in them, work around it in `settings.css` or
your own widgets and say so in the report.

**Framework** (`kite-settings`, package `kitesettings/`): `Gtk.Application`
id `org.kiteos.Settings`, single instance; `/usr/bin/kite-settings [PAGE]`
opens or raises the window on a page (a running instance gets the page
through the command line). A side bar (search field on top, then the pages
with symbolic icons, class `kite-sidebar`) and a content pane (large page
title, then cards of rows: label and description on the left, control on the
right). Default 980 x 640, usable down to 760 x 520, everything reachable at
1366 x 768. A page is `kitesettings/pages/NAME.py` with a class `Page` having
`id`, `title`, `icon`, `keywords`, `build()` (called once, the first time the
page is shown), `shown()` and `hidden()` (start and stop listening: a page
that is not on screen does nothing) and optionally `available()`. A page that
raises while building shows an error card instead of taking the window down.
Search filters pages by title and keywords and can jump to a row. Slow calls
never block the window (`kiteui.run_async`, or Gio's async calls). Root
actions go through `pkexec` with the polkit actions that exist (see how
`kite-power-settings` and `kite-login-settings` do it).

**Pages**, in priority order (ids are the contract):

1. `network`: Wi-Fi on/off, networks with strength and lock icons, connect
   (password dialog), disconnect, forget, wired state, IP details;
   `gi.repository.NM`; scan only while shown.
2. `bluetooth`: BlueZ over D-Bus: on/off, devices with pair / connect /
   disconnect / remove, discovery only while shown; "This computer has no
   Bluetooth" without an adapter.
3. `display`: screens from `wlr-randr` (use `--json` if this version has it,
   else parse the text): resolution and refresh rate, scale, rotation,
   arrangement of two screens (left / right / mirror). Apply with
   `kite-shell-config set output:NAME mode|scale|transform|position VALUE`
   (Wayfire's `[output:NAME]` section; it reloads at once) and a "Keep these
   settings?" dialog that goes back after 15 s. The rig's output is
   `HEADLESS-1`.
4. `sound`: output and input device, volume and mute for each;
   `pactl -f json`; "No sound devices" without a sound server (you may start
   pipewire, wireplumber and pipewire-pulse by hand in your container).
5. `appearance`: wallpaper grid from `/usr/share/backgrounds/kite` (not the
   `login-*` ones) plus "Choose a picture"; writes
   `~/.config/kite/desktop.json` (`{"wallpaper": path}` merged with what is
   there, whole file renamed into place; the shell watches it); text size
   (GSettings `org.gnome.desktop.interface text-scaling-factor`), cursor
   size, icon theme choice (`KiteOS`, `Papirus-Light`, ...), and a note that
   the accent colour follows the wallpaper.
6. `battery`: what `packages/kite-desktop/usr/bin/kite-power-settings` shows
   and does (three-stop power mode pill, charge limit switch where offered,
   what sleep costs, "what the modes do"), calling the same `kite-power`
   commands; battery-only rows hidden without a battery. Also the idle times
   (`~/.config/kite/idle.conf`: `LOCK_AFTER`) and screen-off time
   (`kite-shell-config set idle dpms_timeout N`).
7. `keyboard`: layout (from `/usr/share/X11/xkb/rules/evdev.lst`;
   `kite-shell-config set input xkb_layout|xkb_variant`), repeat delay and
   rate, window keys Chromebook / Standard / Automatic
   (`kite-shell-config keys ...`), a read-only list of the shortcuts (from
   `~/.config/kite/wayfire.ini`, in plain words).
8. `touchpad` ("Mouse and touchpad"): tap to click, natural scrolling,
   pointer speed, disable while typing, left-handed
   (`kite-shell-config set input ...`; option names in
   `/usr/share/wayfire/metadata/input.xml`).
9. `datetime`: time zone, automatic time, 24-hour clock (timedated over
   D-Bus; GSettings `clock-format`).
10. `users` ("Your account"): your picture and the login background; carry
    over `packages/kite-desktop/usr/bin/kite-login-settings`.
11. `apps`: default browser, mail, file manager, text editor, image viewer,
    video and music player (`gio mime` / `xdg-mime`), start-up apps
    (`~/.config/autostart` on/off, as Task Manager's Startup tab does in
    `kite-tasks`), removable drives (`automount`, `automount_open` in
    desktop.json).
12. `drivers`: carry over what `kite-drivers --window` (kite-system,
    `packages/kite-system/usr/sbin/kite-drivers`) shows, calling
    `kite-drivers` for the data and actions.
13. `about`: KiteOS version (`/etc/os-release`, kite-* package versions
    through `dpkg-query`), computer model (DMI), processor, memory, disk,
    kernel; "Check for updates" (opens a terminal running
    `sudo kite-update`: `kite-terminal -e` when it exists, else another
    terminal).

Get the framework and pages 1 to 6 solid first, then the rest; a page you
could not finish must still load and say what is missing. GTK-free logic
(wlr-randr parsing, pactl parsing, xkb list, autostart reading, search index,
desktop.json writing) gets pytest tests. Your report may be up to 450 words:
per page, what was SEEN working and against what (real service or mock).
