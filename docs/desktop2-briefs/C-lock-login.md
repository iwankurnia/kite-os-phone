# Work package C: lock screen, idle, login screen, session switch

Container `kite2-c`, port 6084, screenshot prefix `c-`. Read `CLAUDE.md` and all
of `docs/DESKTOP2.md` first; its "Rules for an agent working on a package" bind
you. The container has no systemd and no logind; `rig.sh sh` commands run as
root.

Your files, all under `packages/kite-shell/`:
`usr/lib/kite/shell/{kite-lock,kite-greeter,kite-idle}`, your own package
`usr/lib/kite/shell/kitelock/`, `usr/bin/kite-lock`,
`usr/sbin/kite-session-switch`, `usr/share/kite/shell/{greetd.toml,lock.css}`,
`etc/pam.d/kite-lock`, plus `tests/shell/test_lock_*.py` and
`test_greeter_*.py`.

Background reading: docs/HANDOFF.md "Login and lock screen, one look" and
"Settings > Login Screen"; `packages/kite-desktop/usr/share/kite/login/kite-login.css`
(the look to carry over: a frosted card with a border, light on every
background, the accent from `@theme_selected_bg_color`);
`packages/kite-desktop/usr/bin/kite-login-theme` and `kite-login-settings`
(where the login background choice, `/var/lib/kite/login-accent.css` and the
user's picture `~/.face` live). XFCE and LightDM are being removed from
KiteOS, so greetd with our greeter becomes THE login screen.

1. **Lock screen** `kite-lock` on `gi.repository.GtkSessionLock` (the
   `ext-session-lock-v1` protocol; Wayfire's `session-lock` plug-in is
   loaded): a lock surface on every monitor, also ones added while locked.
   The wallpaper (`~/.config/kite/desktop.json` key `wallpaper`, default
   `/usr/share/backgrounds/kite/bloom.jpg`) softened once (scale down, then
   up; no live blur), a large clock and date (one update a minute, on the
   minute); a key, click or touch shows the card: the user's picture
   (`~/.face`, else AccountsService's, else a symbolic avatar) in a circle,
   name, a pill-shaped password box, a clear message on a wrong password, a
   Caps Lock hint, battery percentage when there is a battery (UPower), a
   round Sleep button. Authentication with `python3-pam`
   (`pam.pam().authenticate(user, password, service="kite-lock")`) in a worker
   thread; `/etc/pam.d/kite-lock` includes Debian's `common-auth` and
   `common-account`. The password is never logged; the box is cleared after
   each try; only a successful authentication unlocks. A crash must leave the
   screen locked (the protocol's guarantee): show it by killing the locker
   with SIGKILL in the rig and taking a screenshot.
   `/usr/bin/kite-lock`: locks now and returns 0 only once the screen is
   covered (the `locked` signal), so `swayidle before-sleep` can wait for it;
   returns at once when already locked; `--help`. The locker exits after
   unlocking: nothing stays in memory while unlocked.
2. **`kite-idle`** (sh; started by kite-autostart; must `exec` so one process
   remains): `swayidle -w` running `kite-lock` after the idle time, before
   sleep and on logind's lock signal. Times from `~/.config/kite/idle.conf`
   when present (`LOCK_AFTER`; default 600 s, 300 s when `/run/kite/power`
   says `saving` or `balanced` at session start). The compositor switches the
   screen off itself: say which `[idle] dpms_timeout` you recommend for the
   base config. Exit quietly when swayidle is missing.
3. **Login screen** `kite-greeter` for greetd, shown full screen by
   `cage -s`, with the same look and widgets as the lock screen (shared code
   in `kitelock/`): the login background (default and chosen one found the way
   the LightDM greeter configuration does it; move that to a KiteOS file such
   as `/etc/kite/login.conf` if that is cleaner, and say what
   `kite-login-theme` must then write) with `/var/lib/kite/login-accent.css`
   when present; the people (AccountsService, else `/etc/passwd` uids
   1000-59999) with their pictures; a password box; a session chooser listing
   `/usr/share/wayland-sessions/*.desktop` (hidden when there is only one);
   Sleep / Restart / Shut down buttons (logind over D-Bus). It speaks greetd's
   IPC on `$GREETD_SOCK` (4-byte native-endian length + JSON:
   `create_session`, `post_auth_message_response`, `start_session` with `cmd`
   and `env`, `cancel_session`; answers `success`, `error`, `auth_message`
   with `auth_message_type` visible, secret, info or error), multi-step PAM
   conversations included; a wrong password gives a message and a fresh
   session.
   `greetd.toml`: greetd running `cage -s -- /usr/lib/kite/shell/kite-greeter`
   as Debian's greeter user (check the package: `_greetd`), with the keyboard
   layout of `/etc/default/keyboard` passed to cage (a small wrapper script in
   your area is fine). The live ISO logs in without a password: say how
   greetd's `initial_session` should be used for that (the main session wires
   the live hook).
   Test the IPC client against a mock greetd server written in Python (in
   `tests/shell/`), take screenshots of the greeter running inside the rig
   session with `GREETD_SOCK` pointing at the mock, and also try the real
   thing in the container (root: `greetd --config ...` with the headless
   backend variables from `/rig/rig-session`; `greetd` and `cage` are
   installed) and report honestly how far that got.
4. **`/usr/sbin/kite-session-switch`** (root): `wayland` makes greetd with the
   KiteOS greeter the login screen (a systemd drop-in for `greetd.service`
   pointing at our greetd.toml rather than editing greetd's own config,
   `/etc/X11/default-display-manager`, disable lightdm if installed, enable
   greetd), `x11` puts LightDM back when it is installed, `status` says which
   is active. Only ever run by a person or by the installer, never by a
   package script. It checks first and changes nothing half-way, prints what
   it did and how to go back, and has `--root DIR` so it is tested in the
   container with a fake `systemctl` on PATH.
5. Battery first: nothing of yours runs while the session is unlocked except
   swayidle; while locked, one clock tick a minute.
6. pytest for the GTK-free logic: greetd IPC framing and conversation,
   session list parsing, people list, clock text, idle time choice,
   session-switch on a fake root.

Verify in the rig with screenshots: `rig-env kite-lock` locks; a wrong
password stays locked and says so; `kite` unlocks and the session is usable
again; SIGKILL leaves it locked.
