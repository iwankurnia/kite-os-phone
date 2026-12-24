# Work package H2: main's new features on the new desktop

Container `kite2-h2`, port 6092, screenshot prefix `h2-`. Read `CLAUDE.md`,
all of `docs/DESKTOP2.md` (its "Rules for an agent working on a package" bind
you), and the parts of `docs/HANDOFF.md` and `docs/notes/*.md` about the
features below. `main` was merged into this branch (commit 5a642d6); the
other KiteOS session built these features on XFCE, X11 and LightDM. XFCE is
being removed by another agent at the same time (H1, brief
`docs/desktop2-briefs/H1-xfce-out.md`: read it for who owns what). Your job:
make each feature work, and look right, on the new desktop.

## The features and where they are now

All in `packages/kite-desktop/` unless noted (read them all first):
- **Screen scale**: `usr/bin/kite-scale`, `etc/kite/display.conf`, and the
  LightDM greeter's scale `usr/lib/systemd/system/kite-scale-greeter.service`.
- **60 Hz in Battery saver** (refresh rate following the power mode):
  `usr/lib/kite/desktop/kite-refresh`, `etc/xdg/autostart/kite-refresh.desktop`,
  plus `packages/kite-system/usr/sbin/kite-power` and `etc/kite/power.conf`.
- **Sign-in with a finger or a face**: `usr/lib/kite/kite-signin`,
  `kite-face`, `kite-auth-notice`, `usr/lib/kite/desktop/kite-auth-overlay`
  (+ its D-Bus service), `usr/bin/kite-face-settings`,
  `usr/bin/kite-fingerprint-settings`, polkit policies, the installer step
  `shellprocess-kite-signin.conf`, and `scripts/build-howdy.sh` /
  `scripts/kite-howdy/*` (the face engine package, keep as is).
- **Graphics** (NVIDIA, two graphics chips): `usr/bin/kite-gpu`,
  `usr/bin/kite-graphics-settings`, `usr/lib/kite/kite-nvidia`.
- **Firmware updates**: `usr/bin/kite-firmware-settings`.
- `usr/bin/kite-layout` and `usr/lib/kite/desktop/kite-user-init` changes:
  X11 session set-up; see what in them still matters.

## What to do

1. **Settings pages instead of separate windows.** KiteOS Settings
   (`packages/kite-shell/usr/lib/kite/shell/kite-settings` + `kitesettings/`,
   built by package D: you now own it for these additions) gets: in
   `display`, the screen scale (Wayland does it per output: `kite-shell-config
   set output:NAME scale VALUE`, with the keep/revert dialog the page already
   has) and a "Lower refresh rate in Battery saver" switch; new pages or
   sections `signin` ("Sign-in options": fingerprint enrol/remove, face
   enrol/remove, what each needs, the honest security note the face settings
   already show), `graphics` (only where there are two chips or NVIDIA), and
   `firmware` (updates through fwupd). Reuse the existing scripts' logic and
   their pkexec/polkit actions; keep the GTK-free logic testable; the pages
   use `kiteui` and the Settings framework (read `kitesettings/page.py` and
   an existing page first). The old windows' launchers
   (`kite-*-settings.desktop`) become `kite-settings PAGE` or go away (say
   which).
2. **Scale and refresh on Wayland.** Anything that uses `xrandr` must use the
   compositor instead: `wlr-randr` to read, `kite-shell-config set output:NAME
   mode|scale VALUE` to change (Wayfire reloads at once). The refresh-rate
   switch must follow the power mode by an event, not polling (kite-power
   writes `/run/kite/power`: a Gio file monitor in the shell, or kite-power
   calling a session hook; pick, explain); battery first rules apply.
   Scale at login: the greeter (package C's `kite-greeter` inside `cage`)
   should use the same scale (cage has no per-output config: find out what
   works, e.g. `WLR_` variables or a wlr-randr call before the greeter shows,
   and do it).
3. **Sign-in on the new lock and login screens.** Package C's lock screen
   and greeter (`kite-lock`, `kite-greeter`, `kitelock/`: you now own them
   for this) must offer the fingerprint and face as main built them for
   LightDM/xfce4-screensaver: PAM (`pam_fprintd`, howdy's PAM module) through
   the same conversation, a visible "Look at the camera" / "Touch the sensor"
   state with a password fallback, never a weaker path than before (read
   main's notes on what was decided about face sign-in security and keep
   those decisions). `kite-auth-overlay` (an X11 overlay for polkit prompts?
   read it) gets a Wayland equivalent or is shown to be unnecessary.
4. **Installer step**: `shellprocess-kite-signin.conf` and anything in
   `finish-install` that assumes LightDM: coordinate with H1 (H1 owns
   `live/**`; tell the main session what must change there in your report if
   H1 has not done it).
5. Move each file you port from `packages/kite-desktop/` into
   `packages/kite-shell/` (git mv, then adapt), so nothing you need is lost
   when kite-desktop becomes an empty transitional package.

Test in the rig at 1366 x 768 with screenshots you look at: the Display
page's scale and refresh rows on the headless output (it accepts modes), the
Sign-in page against fake `fprintd` (python3-dbusmock has no template: write
a tiny mock or stub the commands) and a stub howdy, the lock screen with a
fake PAM module or stubbed conversation showing the fingerprint state, the
Graphics page hidden on the rig's one virtual GPU and shown against a faked
/sys, the Firmware page against a stub `fwupdmgr`. pytest for the logic.

Report (up to 450 words): per feature what now works on Wayland and was SEEN,
what was decided and why, what only real hardware can prove (sensors,
cameras, NVIDIA, real refresh rates), and what H1 or the main session must
still change.
