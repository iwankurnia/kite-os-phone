# Hand-off

## Start here: paused on 25 December 2026, midday

The owner stopped all agents to move to another app. The agents are gone; what they knew is in `docs/handover/<track>.md` **on their
own branches** (`git show origin/wip/mobile-shell:docs/handover/shell.md`). Everything is pushed. Work folders on the owner's Linux
laptop: `~/Project/Personal/kite-os-phone-wt/<track>`; on another computer, clone and check the branch out.

| Branch, last commit | Hand-over | State and next step |
|---|---|---|
| `wip/review4` 6c152558 | `review4.md` | **First.** The hardware shutdown at 115 C had perhaps no effect (0508), and the phone could not be switched off with a charger in (0507): both compared with Samsung's sources by the main session at 0d7a66b4, right. After that commit 0507 got a time limit and `s2mu004-typec.c` a change that switches the USB port's 5 V off: **read those two again**, then the runs Kernel 51730160955 and Image 51730191379. The charging screen has never run in QEMU |
| `wip/mobile-media` ad6b3657 | `media.md` | nothing half done: merge main, one push, three workflows green, look at the pictures, merge. Wants `kite-torch-symbolic`, three packages in the image, the shell's volume key for the shutter |
| `wip/mobile-calls` d373a1d0 | `calls.md` | main merged; the runs since then have not been read (see the note), then look at the pictures and merge |
| `wip/mobile-background` c673e408 | `background.md` | the joint test with the gestures is unfinished: read Background apps 51729541204 and Motion 51729541168 |
| `wip/mobile-browser` 89aa452d | `browser.md` | works in CI. **The owner decides whether Brave leaves the image** (the branch takes it out): numbers and what would be lost are in the note. Read Browser 51730077262 and Image 51730087753; then an independent audit |
| `wip/mobile-shell` 2738a261 | `shell.md` | the last day's work has not run in CI. Wanted: Image 51730367128 green, which goes through first start, sign-in, home, shades, Task view and lock by touch. Merge last |
| `wip/mobile-kit` fd12b433 | `kit.md` | **do not merge yet** (main has the finished kit). Slow scrolling (17.7 ms a frame, 3.3 earlier) and the stall after an app opens are **not explained**: start with the numbers of run 51730128764. Terminal's keys are written, untried |
| `wip/audit-system` 7cfe3d06 | `audit-system.md` | **do not merge yet**. Round 1 done and fixed; one high finding open: pages of Settings, App Centre and Firewall stay in memory after they are left, probably the kit (`tests/mobile/tools/leak.py`). Then round 2 |

Five red `kite-update` checks in "KiteOS tests" on any branch: merge main (61a463d8).

Then, in this order:
1. Independent audits, at least two rounds for each area until one finds nothing serious (`AUDITS.md`).
2. A full image: `gh workflow run image.yml -f upload=true` on main once Kernel is green; download it to a **new** `~/kiteos-a8`, check the
   sums. **The image in `~/kiteos-a8` now (49f8167) must not be flashed**: it lacks 0500 to 0508.
3. The first flash together with the owner, by `PREPARE-PHONE.md` (steps 1 to 4, unlocking and backup, need no image). OEM unlocking is not
   switched on yet; a SIM without a PIN is still wanted for the modem's tests. The development image shows the kernel's messages.
4. One ranked list of `desktop-lessons/` for the owner. The strongest so far: `OOMPolicy=continue` (a tab that runs out of memory ends all of
   Brave), an installation that dies with App Centre, the buttons under the on-screen keyboard (patch 0007), the microphone recorded by
   Settings > Sound, 77 GB of build artifacts, `rcu_nocbs`, the wake-up section in `kite-resource-report`, the test rig that films the compositor.
5. Later: encrypted storage, updates on the phone, GPS (question below), the clean-up of the laptop (`~/a8-tools/CLEAN-UP.md`; never the phone's backup).

State of main: Kernel and Kernel boot green on 3571178d, Motion on b05db1f0; the image from our own KiteOS passed 38 of 38 checks (run 51673914305). "KiteOS
tests" was red because its made-up packages are for laptops and the runner is ARM; mended in 61a463d8, **not yet seen green**.

## State, 25 December 2026
**The kernel compiles with every driver, options checked, and fits the BOOT partition. Nothing has run on the phone,
and nobody has touched it yet.** Build scripts and CI work (about a minute with the compiler cache).

| Track | Branch | State |
|---|---|---|
| Sound, charging safety, driver review | `wip/audio` | merged; `AUDIO.md`, `DRIVER-REVIEW.md` |
| Video decoding, GNSS transport | `wip/video` | merged, off until tried; `VIDEO.md`, `GPS.md` |
| Modem | `wip/modem` | merged, not enabled until tried; `MODEM.md`. Calls need 2G: there is no free VoLTE for it |
| Power, sleep, screen, small configuration | `wip/power` | merged, deep states off; `POWER.md`. Image 16.7 MB instead of 30.2 |
| Independent review: damage, Wi-Fi and modem security | `wip/review4` | three rounds merged, `SECURITY-REVIEW.md`: read "Before the first start"; the fourth is paused, see the top: switching off on a charger and a charging screen |
| Sensors (rotation, light, proximity): a new driver for the hub; open points of the review | `wip/sensors` | merged; `SENSORS.md`, `SECURITY-REVIEW.md` |
| Image, flashing tools, `PREPARE-PHONE.md` | `wip/image` | merged, 38 of 38 checks in QEMU; `IMAGE.md`. Built from `kiteos/src` since 25 December; the phone's shell comes in with `wip/mobile-shell` |

**The phone's own shell and apps** (owner, 25 December: not KiteOS's as they are, good UX and animation, with research):
rules and sources in `PHONE-UX.md`, drawings in `design/`, our copy of KiteOS in `kiteos/src`.

| Track | Branch | State |
|---|---|---|
| UI kit, keyboard, test pictures of every screen | `wip/mobile-kit` | merged, with the keyboard (opens by itself on a text field); `MOBILE-KIT.md` |
| Gestures and animation in the compositor | `wip/mobile-motion` | merged; `MOTION.md`, `MOTION-CONTRACT.md`. Frame times only the phone can tell |
| Pausing apps, check-ins, sleep, memory | `wip/mobile-background` | merged; `BACKGROUND.md`; next: together with the motion plug-in |
| Browser: little memory, Brave's features (owner, 25 December) | `wip/mobile-browser` | paused, see the top |
| Shell: home, Start, shades, lock, Task view, volume, power menu, share, first start | `wip/mobile-shell` | paused, see the top |
| Phone, Messages, Contacts, Clock, calls | `wip/mobile-calls` | paused, see the top |
| Settings, App Centre, Task Manager, Firewall, Drivers | `wip/mobile-system` | merged; `MOBILE-SYSTEM.md` |
| Files, Camera, Music, Video, Preview, Notes, Text, Terminal, Calculator, Screenshot, Recorder, Paint, Fonts | `wip/mobile-media` | paused, see the top |

Merge order: review4, media, calls, background, browser, shell (with a green Image run that starts it).

Each branch is read by the main session before it is merged; what could harm the phone is checked against Samsung's
sources again. After the merges: an independent review of the whole, the full image build, then the owner's first
steps with the phone. Lessons for laptops: `desktop-lessons/`.

## Owner's decisions (24 December 2026)
- Base: **mainline Linux 7.3**, in place of the 21 December plan (Samsung 4.4 + Android container).
  Samsung's Android kernel may be used freely, as a source of drivers and register values and as the fallback.
- Goal: all hardware working, smooth for daily use, low memory use, excellent battery life. Where a Linux service
  does not do the job, write our own. Modular, so that the next phone is easy.
- Commit, push and merge without asking **in this repository only**. kite-os keeps review-before-commit.
- This repository is public since 24 December 2026 (the owner's choice, for free builds). No release (a published
  image) without the owner's word.
- The phone is to hand and may be wiped. Ask the owner for anything physical.
- The owner uses the laptop meanwhile: no kernel compiles, containers or VMs there. Build in GitHub Actions.
- Use several sub-agents (Opus or lower) and fix every bug found on the way.

## How KiteOS comes in
As a copy in `kiteos/src` (git subtree of release 2026.12.16), changed here for the phone; later releases are merged with
`git subtree pull`. The image is built from it (`IMAGE.md`); only the first one, for the test of the hardware, came from the pinned release.

## Facts, read from sources and not tried on the phone
- Pin 7.3.11: linux-7.3.11.tar.xz, sha256 8113b22d40f3b971283e134e5c666b3ad7f3874d9c1e9bbc0356ca3ff6cfc65e.
  The imported patches were made against 7.3 / 7.3.7: that they apply to 7.3.11 is unchecked.
- The port's notes list as working: display (DECON KMS), Mali-G71 on Panfrost, touch, SCSC Wi-Fi and Bluetooth, ABOX
  sound, CPU and GPU frequency scaling, cpuidle C2, charger, USB-C roles. Many of those notes were written for its
  twin, the SM-T510 tablet.
- **Sleep**: the port masks suspend because "s2idle glitches the ABOX and drops Wi-Fi". Fixes for sound and touch
  across suspend went in on 12 December, the same day it was switched off.
- **Rear camera** is unfinished; **video decoding** (MFC) was tried and reverted on 13 December.
- **Bluetooth calls** (HFP) do not work: the firmware sends call sound to the ABOX, whose Bluetooth side is not ported.
- GTK 4 needs GSK_RENDERER=cairo: shader derivatives are broken on the G71.
- **Modem**: a new driver and daemon since 24 December, tested in software only, never on the phone: `docs/MODEM.md`.
  Before that there was no driver in the port. Samsung's is `drivers/misc/modem_v1` + `drivers/misc/mcu_ipc` in
  exynos7885-dev/kernel_samsung_exynos7885 (lineage-18.1), options SEC_MODEM_SS310AP, LINK_DEVICE_SHMEM, CP_PMUCAL,
  CP_SECURE_BOOT. Open user space to learn from: benoirczar-ml/galaxy-s10-shannon-modem-aarch64-nura (S10, another
  Shannon modem: texts, call control, LTE data; no call sound), manoedinata/samsungipcd and its libsamsung-ipc
  branch shannon-lte-data (Galaxy J4: LTE data).
- Boot: S-Boot starts uniLoader (ivoszbg/uniLoader at 667b7696e7fb), which holds Image, device tree and initramfs.
  The image must fit the 32 MiB BOOT partition. mkbootimg: base 0x10000000, page 2048, kernel 0x8000, ramdisk
  0x01000000, tags 0x100, header version 1. **Never flash mainline to RECOVERY** (boot loop on the twin tablet).
- KiteOS packages built for amd64 only: kite-wayfire, kite-cage, the Wayfire plug-ins, kite-qt-style.
  kite-git-credentials, kite-phone and kite-wifi-channels are marked amd64 too.

- **Vendor files:** the phone's stock firmware has no VENDOR partition; they are in SYSTEM under `vendor/` (seen in a
  dump of A530FXXULCUK6). Where a document here says "VENDOR partition", look there too. LineageOS 18.1 lays the
  partitions out differently.
- Samsung's reserved memory areas that the port had left to Linux are in `exynos7885-jackpotlte-memory.dtsi`.

- **Generation M firmware, read on 25 December 2026** (A530FXXUMCZC1, March 2026, region NEE, Android 9; five files, checksums
  good, kept outside the repository; `A530FXXUMCWA1` itself is on none of Samsung's lists, and a phone on generation M cannot
  go back to L):
  - every file `firmware.conf` asks for is in SYSTEM under `vendor/`, within its size range; `exynos7885_acpm_fvp.fw` and
    `ssp_stmf410_a2018.fw` (no longer asked for, `SENSORS.md`) are in the kernels of BOOT and RECOVERY with exactly the checksums we expect;
  - the modem's image has BOOT, MAIN, **VSS** (voice, 2,255,276 bytes, load address 0x47900000 = offset 0x7900000: the start of
    our `modem_voice` area) and an NV part of 1 MiB. So the voice software that call sound needs is there.

## To do after the merges
1. Independent review of the merged tree (also not read by anyone yet: the SCSC Wi-Fi code, e.g. the array on the stack
   sized by `num_rings` in `nl80211_vendor.c`; most of ABOX; the USB PHY).
2. Full image from main, QEMU test, sizes.
3. `PREPARE-PHONE.md` checked by the main session, then the owner backs up EFS, modem and PARAM **before anything else
   changes**, and follows it.
4. First start on the phone, then the test plans in this order: battery temperature, first hour of charging (watched),
   screen, touch, Wi-Fi, sound, sleep, modem, cameras, video, GNSS.
5. The best desktop lessons as one list for the owner.
6. Switching off with a charger in: Samsung's kernel then restarts with INFORM2 = 0, S-Boot starts it in its charging mode and it
   shows a battery. Our start-up image knows no such mode, so the phone would start KiteOS again. Wanted: see on the phone what
   S-Boot hands over, then a charging screen in the start-up image (battery level, screen off after 10 s, power button starts).
7. Open question to the owner: Samsung's closed GNSS program in its own folder, and may it fetch assistance data?
