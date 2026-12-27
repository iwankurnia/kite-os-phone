# KiteOS: notes for Claude Code

KiteOS is a lightweight Debian 13 ("trixie") distribution for laptops and
desktop computers with Intel or AMD processors, with good battery life as a
goal on all of them. It began on, and must keep working on, the owner's
**HP Chromebook 11 G8 EE** (board VORTICON, Gemini Lake N4020, 4 GB RAM,
32 GB eMMC, MrChromebox UEFI firmware); his **Lenovo Yoga Slim 7 14IMH9**
(83CV, Core Ultra 7 155H, Secure Boot on) is the second machine it is checked
on. It is built as a live/installer ISO with live-build and KiteOS's own installer.

**Read [docs/HANDOFF.md](docs/HANDOFF.md) first.** It has the full history,
decisions, test results, known issues and the open to-do list from the session
that built this.

## Conventions
- Prose, UI text, comments and docs use **British English**. Code identifiers stay as they are.
- **Many computers, by detection** (owner, 2026-12-01): nothing may assume the Chromebook. Find out what
  the hardware is and has (`/sys`, DMI, the drivers loaded) and act on that; a setting for one model goes
  in a table that does nothing elsewhere (`/usr/share/kite/hardware/quirks`, `kite-chromebook`). Firmware
  for all hardware is on the ISO (`kite-firmware.list.chroot`); the installer keeps what a computer uses
  (`kite-drivers`). Every change still has to leave the Chromebook as it was.
- Keep the system light: no Recommends, no docs, nothing always-on that the owner didn't ask for.
- **Battery first** (owner, 2026-12-01): every new feature is built with the battery in mind. Wait for events
  (D-Bus signals, udev, inotify, `xfconf-query -m`) instead of polling on a timer; no new always-running
  process, timer or animation loop without saying what it costs; anything that does run while idle should
  slow down or stop in Battery saver (`/run/kite/power` says `saving`, `balanced`, `ac` or `full`); new
  hardware features go through `kite-power` so the three power modes cover them. Say in the hand-off what
  the feature costs on battery and how that was measured (or that only the device can tell).
- **Every fix reaches installed machines through `kite-update`** (owner, 2026-12-12). `kite-update` installs
  only kite-* packages that are newer in the newest full release of the machine's line, so a fix that lives
  only in `live/` (package lists, hooks, Calamares, boot theme) reaches nobody until a reinstall. Put the fix
  in a kite-* package (`packages/kite-*`, `patches/` kite-* builds, compositor plug-ins) and bump its version;
  if it changes config or state already on disk (/etc, user settings, a Debian package to add or remove),
  migrate it in the package's maintainer scripts so an updated machine ends up like a fresh install. It ships
  in a full release (not draft or pre-release) on the right line, with the .debs and `kite-packages.sha256`
  attached; plug-ins need `build-compositor.yml` first. In the hand-off, name the package and version that
  carries the fix, and check it with `kite-update --check` once released.
- **Branch and release numbers** (owner, 2026-12-21): all work happens on **main** (v2.x was merged into
  it and is no longer worked on; v1.x has ended). KiteOS releases are numbered **[year].[month].[increment]**,
  tags `vYYYY.M.N` with no leading zeros (`v2026.12.1`, the next one in December `v2026.12.2`, then
  `v2027.1.1`). Only the release number changed: each kite-* package keeps its own version, and computers
  keep their line from kite-desktop (2.x), so `kite-update` (FOLLOW_MAJOR None: any tag from 2 up, compared
  as numbers) moves 2.x computers to these releases. Release notes: `docs/release-notes/<version>.md`.
- Never commit build output (`out/`, `live/chroot`, `live/binary`, `live/cache`, generated `live/config/*`; see `.gitignore`).
- Vendor signing keys are checked by key ID in `scripts/fetch-vendor-keys.sh`. If a vendor rotates a key, verify it against the vendor's website before updating the ID.

## Commands
```bash
sudo tests/run-all.sh                 # shellcheck + XML/YAML + unit/integration tests (must pass)
sudo ./build.sh                       # build the ISO in a debian:trixie container -> out/
sudo tests/test-packages-chroot.sh trixie https://deb.debian.org/debian   # install test of the .debs
tests/desk/pictures OUT --only start  # pictures of windows and pop-ups from this checkout, with what is wrong (all of them at each push: pictures.yml)
tests/vm/kitevm.py --help             # drive a QEMU test VM (boot, click, type, OCR, serial shell)
```

## Layout
- `packages/kite-*`: the four KiteOS .deb packages (system, chromebook, desktop, storage), built by `scripts/build-packages.sh`
- `live/config/package-lists/`: what the ISO carries: base, firmware (also read by `scripts/fetch-firmware.sh`), peripherals, desktop, apps
- `patches/<package>/`: KiteOS patches to Debian packages, built by `scripts/build-patched.sh` under a kite-* name (kite-wayfire = Debian's Wayfire with X11 apps drawn at the screen's own resolution and the login page's picture as its first frame; kite-cage = Debian's cage, the login screen's compositor, with that picture until the page has drawn)
- `qt/kite-qt-style/`: KiteOS's look for Qt apps (style, icon engine), built by `scripts/build-qt-style.sh`
- `live/`: live-build config: package lists, hooks, the installer (`usr/lib/kite/installer`), boot menu theme
- `artwork/`: SVG sources; `render.sh` renders PNGs; `render-start.py` draws the start screen (Plymouth, the USB stick's menu). `artwork/icons`: the icon theme's generator (`kite-icons.py`, coloured icons) and `symbols.py`, which says which Fluent System Icon each one-colour name shows
- `tests/`: unit tests, a private desktop from the checkout with pictures, random use and memory (`tests/desk`), Wi-Fi on software cards (`tests/wifi`), VM driver (`tests/vm`), measurement helpers (`tests/measure`), a window of every control per toolkit (`tests/toolkits`), web apps with the real Brave on a desk (`tests/webapps/run`)
- `docs/`: user docs, `TEST-REPORT.md`, `HANDOFF.md`
