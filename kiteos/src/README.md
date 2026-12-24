# KiteOS

A lightweight Linux distribution based on **Debian 13 "trixie"** for laptops,
2-in-1s, tablets and desktop computers with Intel or AMD processors, built
around battery life. It began on the **HP Chromebook 11 G8 EE** (board
`VORTICON`, Intel Celeron N4020 "Gemini Lake", 4 GB RAM, 32 GB eMMC), which it
still fits, and is also set up for the Lenovo Yoga Slim 7 14IMH9. The USB
stick starts with Secure Boot on or off, on UEFI or legacy BIOS, and carries
firmware for the common Wi-Fi, Bluetooth, graphics and sound chips;
installing keeps what the computer uses, and **Drivers** adds more from the
stick later.

The newest release is **[KiteOS 2.2.1](https://github.com/iwankurnia/kite-os/releases/latest)**
(2.x line, branch `v2.x`). Computers on the 1.x line (XFCE, branch `main`) stay on
1.x; moving to 2.x is a new installation.

| | |
|---|---|
| **Desktop** | KiteOS's own desktop on Wayland: the Wayfire compositor with KiteOS plug-ins, and a shell written for KiteOS, laid out like Windows 11. A taskbar with Start and the apps in the middle (drag to arrange; it can hide itself only while a window is maximised), Quick settings and the calendar beside the clock, notifications, Task view with several desktops, Alt+Tab, three-finger swipes and window previews on the taskbar. Frosted glass on the taskbar, Start and pop-ups, and Mica in every KiteOS app. The accent colour comes from the wallpaper; KiteOS icon theme, Fluent theme, Inter font, twelve KiteOS wallpapers. X11 apps run through XWayland. |
| **Tablets and touch** | A tablet layout with a dock, edge swipes, touch-and-hold to grab and long press for a right click, and an on-screen keyboard that comes up by itself (it can split or float, and works on the lock and sign-in screens). Screen rotation with the touch screen and pen turning with it, tablet mode when a keyboard is detached, and a Touchpad mode. |
| **KiteOS apps** | Files (with drives, partitions and network places), Terminal, Text Editor, Preview (pictures and PDFs, with editing), Camera, Calculator, Screenshot (with long captures and screen recording), Task Manager (with GPU and battery health), Music, Video, Settings and **App Centre** (Debian's app catalogue, updates, KiteOS extras). Every KiteOS app fits a window as small as 360 × 400. |
| **Other apps** | **Brave**, **ONLYOFFICE Desktop Editors** and **Visual Studio Code** from their vendors' official APT repositories, and **git** from Debian. Brave's Rewards, Wallet, VPN and Tor are turned off by policy to keep it light. VLC and the rest of Debian are in App Centre. |
| **Your phone** | **KiteOS Phone**, an optional extra from App Centre: an Android phone's apps in their own windows (decoded on the graphics chip, with mapped keys and touchpad scrolling), its screen, notifications, one clipboard, its photos and files, its sound, and media controls, over Wi-Fi or a cable. |
| **Sound** | Speaker enhancement with sound modes (Music, Movie, Voice), virtual bass, wider stereo and a volume leveller; headphone correction for about 4,000 models and a headphone boost; noise reduction on the built-in microphone. |
| **Battery and power** | Balanced, Battery saver and Best performance modes, a charge limit where the laptop supports it, automatic brightness (from the light sensor or, without one, the front camera; it learns from you), windows hidden behind others stop drawing, and the desktop waits for events rather than polling. The power button can also lock and switch the screen off, as on a phone, with separate choices for two presses and a hold where the button can report them. |
| **Boot and sign-in** | Hidden GRUB menu, KiteOS splash screen (Plymouth), and the KiteOS sign-in screen (greetd) with the same look as the lock screen. Finger and face sign-in (Howdy) where the computer has a reader or an infrared camera. |
| **Hibernation** | A swap file of RAM (kept free for hibernating) + max(10 GB − RAM, 2 GB) for apps is created at install time, and `resume=` / `resume_offset=` are set up automatically. Closing the lid suspends; after 60 min the machine hibernates. It also hibernates on critical battery and after 30 min idle on battery. The lock screen is drawn before the computer sleeps. |
| **Low memory** | zswap (zstd-compressed RAM cache in front of the swap file; unlike zram, it works with hibernation), earlyoom to end the biggest browser tab rather than freeze, a small journal, no Recommends and no docs. |
| **When something goes wrong** | Ctrl+Alt+Delete opens a safety screen (restart the desktop without losing your windows, sign out, restart), apps that stop responding can be closed or reopened, and **Settings → Troubleshoot** restarts Wi-Fi, Bluetooth, sound or the desktop, repairs an update or goes back to the previous version, and has a system log and a problem report. |
| **External storage** | App Centre installs an app to the internal disk, then can copy its program files and/or its settings and data to a USB or SD disk and symlink them back. APT refuses to touch those apps while the disk is unplugged, and their launchers say "connect your disk" instead of failing silently. |
| **Chromebook hardware** | Keyboard via `keyd`: tap Search for the menu, the top row works as printed, Search + top row = F1–F10, Search + Backspace = Delete, Search + arrows = Home/End/PgUp/PgDn. Audio through SOF with the Chromebook UCM profiles (`alsa-ucm-conf-cros`), and the touchpad ignores input while you type. |
| **Installer and updates** | A live USB with KiteOS's own installer (erase the disk, install alongside Windows or another Linux, or choose a partition; optional encryption); language, network, account and the rest are set at the first start. Installed computers update KiteOS's own packages with `kite-update` (also in App Centre), from the newest release of their line; Debian's packages update through APT as usual. |

## Quick start

1. **Chromebooks only: replace the firmware (one-time).** Flash
   MrChromebox's UEFI firmware. The HP Chromebook 11 G8 EE needs its battery
   disconnected while you do it. Follow **[docs/FIRMWARE.md](docs/FIRMWARE.md)**
   carefully. Other computers skip this step.
2. **Get the ISO** from the
   [latest release](https://github.com/iwankurnia/kite-os/releases/latest).
   It is about 2.4 GB, so it comes in parts; join them and check the result:
   ```bash
   cat kiteos-2.2.1-amd64.iso.part* > kiteos-2.2.1-amd64.iso
   sha256sum -c kiteos-2.2.1-amd64.iso.sha256
   ```
   On Windows: `copy /b kiteos-2.2.1-amd64.iso.part00 + kiteos-2.2.1-amd64.iso.part01 kiteos-2.2.1-amd64.iso`.
   To build it yourself, run `sudo ./build.sh` (see [docs/BUILD.md](docs/BUILD.md)).
3. **Write the ISO to a USB stick**, plug it in, power on and choose the USB
   drive from the boot menu (**Esc** on the Chromebook). On the stick's
   menu choose **Install KiteOS** (or **Try KiteOS**, then **Install KiteOS**
   on the taskbar), pick where it goes, and restart. The first start asks
   for region, keyboard, network, updates, your account, sign-in and extras.
   See [docs/INSTALL.md](docs/INSTALL.md).
4. After the first reboot, check hibernation:
   ```bash
   sudo kite-hibernate-setup --check
   ```
5. Later, update KiteOS's own packages with `sudo kite-update` (or from App
   Centre); `kite-update --check` shows what would change.

## Using it

- [docs/USING.md](docs/USING.md) covers the desktop, the keyboard, hibernation, and installing apps on an external disk.
- [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) covers audio, keyboard, hibernation, the splash screen, sign-in, and recovery.
- [docs/release-notes/](docs/release-notes/) has what changed in every 2.x release.
- [docs/phone/](docs/phone/) covers KiteOS Phone.

## Why these choices

| Constraint | Decision |
|---|---|
| 4 GB RAM, of which Brave needs most | A desktop of its own instead of GNOME or Plasma: one compositor process (Wayfire, in place of an X server, a window manager and a compositor) and one shell process (taskbar, Start, notifications, quick settings) written in Python and GTK 3, waiting for events rather than polling. |
| Battery life on every computer | Nothing always-on unexamined: covered windows stop drawing, the microphone and its noise reduction sleep while nobody records, and the power modes change what runs (Battery saver also caps the screen at 60 Hz). Hardware is detected at boot, so one ISO suits many computers. |
| Hibernation must work | ext4 root and a swap file (not zram), resume configured by `kite-hibernate-setup`. zswap supplies the compression that zram would have. Suspend-then-hibernate only switches on once resume is verified, so a broken setup can't leave the lid doing nothing. |
| 32 GB eMMC | `--no-install-recommends` throughout, no package docs, weekly `fstrim` instead of continuous discard, journal capped at 64 MB, firmware the computer does not use removed after installing, and the installer removes itself. |
| Slow eMMC | `noatime`, earlier dirty-page writeback, and `vm.swappiness=100` (swapping into zswap is cheaper than re-reading files from eMMC). |
| Chromebook keyboard and audio | The top-row layout is read from firmware (`function_row_physmap`) at every boot. Audio UCM files are applied only on Google hardware and re-applied after `alsa-ucm-conf` upgrades. |
| Fixes must reach installed computers | Every fix ships in a `kite-*` package with a new version, published on a GitHub release, and reaches computers through `kite-update`; a fresh ISO is never the only way to get it. |

## Repository layout

```
build.sh                    ISO build entry point (runs live-build in a Debian 13 container)
packages/
  kite-system/              hibernation, zswap, memory/OOM tuning, power modes, hardware detection, boot splash, GRUB, kite-update
  kite-chromebook/          keyd keyboard map generator, Chromebook audio UCM, libinput quirk
  kite-shell/               the desktop: session, shell, Start, lock and sign-in screens, on-screen keyboard, Settings, apps, icons, artwork
  kite-storage/             kite-storage CLI + App Centre (GTK 3), APT safety hooks
  kite-phone/               KiteOS Phone (optional extra, not on the ISO)
  kite-git-credentials/     Git Credential Manager, set up for git (optional extra, not on the ISO)
  kite-desktop/             empty since 2.0: moves a KiteOS 1.x computer to kite-shell
compositor/kite-wayfire/    KiteOS's own Wayfire plug-ins (kite-wayfire-plugins: animations, Task view, touch and edge swipes, rotation, power key, phone keys)
live/                       live-build config, KiteOS's installer (kite-installer, kite-install-run), boot menu, test flavours
scripts/                    package builds (KiteOS, compositor plug-ins, Howdy), firmware and phone tools, vendor repository keys
artwork/                    SVG sources for the logo, wallpaper, splash (render.sh → PNGs)
tests/                      unit/integration tests, VM and VMware test beds, a UI preview renderer
docs/                       guides, hand-off, release notes (one file per release)
.github/workflows/          build the ISO and packages, build the plug-ins, VM test
```

## Status

**Releases:** pushing a `v*` tag runs the tests, then builds the packages and
the ISO on GitHub. The packages go on the release first, so installed
computers can update about 15 minutes after the tag; the ISO follows, a
virtual machine boots, installs and checks it, and only then is the release
marked Latest. Release notes are written in
[docs/release-notes/](docs/release-notes/) before the tag. The whole process
is in [docs/HANDOFF.md](docs/HANDOFF.md#releasing).

**Real hardware:** KiteOS 2.x runs every day on the HP Chromebook 11 G8 EE and
on a Fujitsu laptop used for development.

**Footprint:** measured in containers on 2026-12-02 (not on real hardware),
the KiteOS 2 desktop at idle uses **about 209 MiB** of RAM (PSS) in 9
processes, against 335 MiB in 31 processes for the XFCE desktop of 1.x, and
it reaches the taskbar about half a second sooner. Details in
[docs/FOOTPRINT-v1-v2.md](docs/FOOTPRINT-v1-v2.md). The earlier end-to-end
VM test of 1.x (installer, hibernation, apps on a USB stick, RAM with Brave
and ONLYOFFICE) is in [docs/TEST-REPORT.md](docs/TEST-REPORT.md).

## Continuing development

See [docs/HANDOFF.md](docs/HANDOFF.md) for the full project state, decisions,
gotchas and to-do list. `CLAUDE.md` gives Claude Code the same pointers.
Run `sudo tests/run-all.sh` before committing.

## Credits

- [MrChromebox](https://mrchromebox.tech) UEFI firmware.
- Audio UCM profiles from [WeirdTreeThing/alsa-ucm-conf-cros](https://github.com/WeirdTreeThing/alsa-ucm-conf-cros) (BSD-3-Clause, vendored at a pinned commit).
- Keyboard mapping logic adapted from [WeirdTreeThing/cros-keyboard-map](https://github.com/WeirdTreeThing/cros-keyboard-map) (BSD-3-Clause).
- Headphone correction data from [AutoEq](https://github.com/jaakkopasanen/AutoEq).
- KiteOS Phone uses Android's `adb` and [scrcpy](https://github.com/Genymobile/scrcpy); face sign-in uses [Howdy](https://github.com/boltgolt/howdy).
- Debian, Wayfire, greetd, cage, keyd, PipeWire and Plymouth.
- Fluent theme by [vinceliuice](https://github.com/vinceliuice) (GPL-3.0); icons are KiteOS's own (third-party apps keep their own icons).

KiteOS is an unofficial personal build. It is not affiliated with Google, HP, Lenovo, Fujitsu, Debian, Brave, ONLYOFFICE or Microsoft.
