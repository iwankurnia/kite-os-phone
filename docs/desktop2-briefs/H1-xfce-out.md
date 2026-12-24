# Work package H1: XFCE out, kite-shell becomes the KiteOS desktop

Container `kite2-h1`, port 6091, screenshot prefix `h1-`. Read `CLAUDE.md`,
all of `docs/DESKTOP2.md` (its "Rules for an agent working on a package" bind
you), and `docs/HANDOFF.md` from "Many computers" to the end. `main` was
merged into this branch on 2026-12-01 (commit 5a642d6): it added legacy BIOS
boot, NVIDIA, face and fingerprint sign-in, screen scale, 60 Hz in Battery
saver. Another agent (H2) ports that session's *features* to the new desktop
at the same time; you do the packaging and the system around it.

The owner: "I want to remove xfce completely". After your work an ISO built
from this branch has no XFCE, no LightDM, no X11 desktop session; KiteOS's
desktop is kite-shell on Wayfire, the login screen is greetd with our
greeter. XWayland stays (X11 apps still run).

## Your files

`packages/kite-shell/DEBIAN/*` (control, postinst, postrm, preinst, triggers);
`packages/kite-desktop/DEBIAN/*` only to turn it into a transitional package
(see 1); `live/**` (package lists, hooks, `live/auto/config`,
`includes.chroot` incl. Calamares modules and `finish-install`); `build.sh`;
`scripts/build-packages.sh`, `scripts/build-patched.sh` and their wiring of
`scripts/build-compositor.sh`; `packages/kite-system/usr/bin/kite-update`
(its replacement list only); `tests/run-all.sh`, `tests/test-system.sh`,
`tests/test-packages-chroot.sh`, a new `tests/test-shell.sh`,
`tests/vm/ci-vm-test.sh`, `tests/vm/install-flow.sh`; `.github/workflows/*`;
`README.md`, `docs/INSTALL.md`, `docs/USING.md`, `docs/BUILD.md`,
`docs/TROUBLESHOOTING.md`. Files under `packages/kite-shell/usr/**` are
other agents' work: move files INTO them (step 2) but do not rewrite them.
Do not touch: `packages/kite-shell/usr/lib/kite/shell/kitesettings/**`,
`kitelock/**`, `kite-greeter`, `kite-lock` (H2 works there), Task Manager,
App Centre and `kite-drivers` (package G works there).

## What to do

1. **Packages.** `kite-shell` takes over: `Provides: kite-desktop`,
   `Replaces`/`Breaks: kite-desktop (<< 2.0~)`, Depends on everything the
   desktop needs (from kite-desktop's control, minus every xfce4-*, xfwm4,
   picom, lightdm*, kite-docklike, kite-screensaver,
   kite-power-manager-plugins, x11-only tools such as xprop/wmctrl/xdotool,
   gir1.2-wnck-3.0, mate-polkit only if a Wayland polkit agent replaces it:
   check that something answers polkit prompts on Wayland, e.g. our own small
   agent is out of scope, so pick a Debian one that works on Wayland such as
   `lxpolkit` or keep `mate-polkit` if it runs under XWayland; prove it with a
   pkexec prompt in the rig). Version 2.0.0. `kite-desktop` becomes an empty
   transitional package version 2.0.0 that Depends on kite-shell, so
   `kite-update` on installed machines moves them over. The four patched
   XFCE packages (`patches/xfce4-*`) leave the build; `kite-wayfire-plugins`
   (scripts/build-compositor.sh) joins it and is a Depends of kite-shell.
2. **Assets kite-shell needs that live in kite-desktop today**, moved (git
   mv) into `packages/kite-shell/` at the same paths: wallpapers, login
   backgrounds, avatars, `greeter-logo.png`, `kiteos.svg/png`, the Brave
   wrapper and `brave-flags.conf`, the Brave policy, `45-kite-plain.conf`,
   `mimeapps.list` (pointing at the new apps: kite-files, kite-text,
   kite-images, vlc), the `kite-accent` script (it has a Wayland path),
   polkit policies still used, `/usr/share/kite/xdg/applications/*` hide
   rules that still apply, and whatever main's new sign-in/scale/graphics
   features need at runtime (coordinate with H2 by reading its brief:
   `docs/desktop2-briefs/H2-port-features.md`; H2 moves the files it ports
   itself). Everything X11/XFCE in kite-desktop is NOT moved: list it in your
   report (it disappears with the transitional package).
3. **Login.** LightDM out, greetd in: `greetd` + our greeter
   (`/usr/share/kite/shell/greetd.toml`, written by package C) as the
   display manager on the ISO and on installs: Calamares' `displaymanager`
   module (greetd is not one of its built-ins: replace that step with a
   shellprocess that runs `kite-session-switch wayland --root` on the target,
   or whatever works), the live session logging in without a password through
   greetd's `initial_session` (see the comment in greetd.toml), the
   `0500-kite-live-session` hook, `kite-session-switch`'s use by the
   installer. Main's `kite-scale-greeter.service` (LightDM scale) is H2's.
4. **ISO package lists**: no XFCE, LightDM, picom, ristretto, mousepad,
   thunar, xfce4-terminal, xarchiver, xfce4-screenshooter, xfce4-appfinder;
   add wayfire, xwayland, greetd, cage, swayidle, the gir packages kite-shell
   needs, libgtk-session-lock0, python3-pampy, gvfs, udisks2, libarchive-tools.
   Keep apps (Brave, ONLYOFFICE, VS Code, VLC), firmware, peripherals, and
   everything main added (BIOS, NVIDIA, howdy).
5. **kite-update**: its TAKES_PLACE_OF list and anything that names
   kite-docklike/kite-screensaver/kite-power-manager-plugins so an installed
   v1.5 system updates cleanly to the new packages and the XFCE packages can
   be removed (say in the report which `apt` command removes them; never
   remove them from a maintainer script).
6. **First login on an upgraded machine**: an account that used XFCE gets the
   new session and keeps its wallpaper (kite-shell-init already reads it from
   xfconf files: verify), its keyboard layout, its window-key choice.
7. **Tests**: `tests/test-system.sh` checks many XFCE things: remove or rewrite
   each, keeping every non-desktop check; `tests/test-shell.sh` runs
   `python3 -m pytest tests/shell` (headless tests only, `-m "not display"`
   or the files' own skips); wire it into `tests/run-all.sh`. Run the whole
   suite in your container (`sudo tests/run-all.sh` as the docs say; install
   what it needs inside the container and list it) and get it green.
   `tests/vm/ci-vm-test.sh`: its checks of the desktop (OCR of XFCE things,
   lightdm) become checks of the new session (greetd running, kite-shell
   running, wayfire running, the taskbar on screen); you cannot run the VM
   here (no KVM in Docker Desktop): make it consistent and say what is
   unproven.
8. **Docs**: README, INSTALL, USING, BUILD, TROUBLESHOOTING say XFCE nowhere
   any more and describe the new desktop briefly.
9. **Build proof**: `scripts/build-packages.sh` and
   `scripts/build-compositor.sh` produce every .deb in your container, and
   `tests/test-packages-chroot.sh` (or a hand-made equivalent: a fresh
   debian:trixie container, `apt install ./kite-*.deb`) installs them
   together without errors; then start the session from the INSTALLED
   packages in that container (rig-style) and take screenshots of the desktop
   and of the greeter. An ISO build is NOT expected here (it needs a GitHub
   run, which only the owner starts).

Report (up to 500 words): what changed per area, what was proven how, the
test suite's numbers, what is unproven (VM, real hardware), the X11 files that
go away with kite-desktop, and what the owner must run on an installed
machine.
