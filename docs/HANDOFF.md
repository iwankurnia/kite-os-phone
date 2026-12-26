# Hand-off

## Start here: going on since 25 December 2026, 12:20

Paused at midday for a move to another app, then started again with new agents, one for each branch below. What the former ones knew is in
`docs/handover/<track>.md` on the branches. Work folders on the owner's Linux laptop: `~/Project/Personal/kite-os-phone-wt/<track>`.

**25 December, 18:10.** On main: kernel with four reviews, every app with its audit, background, kit, **the shell**. **The owner's decisions, 25 December 2026, 19:55:** (1) Brave: "no, just use our browser". (2) Updates are signed, the key is GitHub's: "no put the key on the github
build env": secret `KITE_RELEASE_KEY` in the environment `release` (main only); it exists nowhere else and cannot be read back; public half `2026-1.pem`. (3) Wi-Fi passwords
stay outside the encrypted home. (4) No separate long password after a restart.
**State 26 December, 02:25.** On main: the updates, audited and signed in GitHub's build (the real key has signed nothing yet); the shell with its touch faults mended; the gestures',
the kit's and the browser's audits; a busy app loses no swipe; the power button lights a dark screen whatever keeps it awake (`patches/wayfire/17`); **the encryption of the owner's
home** (core read by the main session, three audit rounds). Running: main's Image run with all of it, `wip/passwords` (saved passwords in the browser; the owner: yes; then an
independent audit), `wip/audit-fluid` (the final audit of fluidity). Then: the phone sleeps before the first sign-in after a restart (`phonelock/dark.py` only goes black; the
processor stays awake), the final audit of function on the full image, the image for the owner, the step for the laptops. Tests: the laptop first, then GitHub (`CLAUDE.md`).
**State 26 December, 08:20.** Main 2e273b34 is green, Image 51856099684 with 140 of 140; the kernel with encryption is built (51835650544); the release trial with `kite-crypt` was green
(51838766589). Merged since: saved passwords in the browser with their independent audit (`passwords.md`). Running: the final audit of function (`wip/audit-function`, with the work of
four helpers), `wip/from-laptops`. After both: main's round, a last short look at what changed, the image for the owner, the late lessons to the laptops' session. The week's usage limit
stands at 83 % until 17:00 today.
**For the owner:** should the list of saved sites and names ask for the PIN, too? (Now only opening one does, as in Chrome.)
**Back from the laptops, to take over before the image** (their session, 05:10; readable in `~/Project/Personal/kite-os`, branch `claude/interrupted-copies`, never changed from here):
(1) `kitemedia/files/journal.py`: Continue merges into a folder that was there before without asking, asks about links it made itself, can run twice, loses its offer when there is
no room; theirs is mended (`kitefiles/journal.py`, `tests/shell/test_files_journal.py`). (2) A display has one filter for its globals: `kite-sandbox.hpp` replaces that of
`patches/wayfire/01` (X11 programs at the screen's own resolution); their patch 22 joins both. (3) Their patch 21: a setting that is written lights a dark screen; 19: a plain colour
instead of Wayfire's yellow picture when the lock screen dies; 18 and 23: look whether we need them.
**Before the owner's image, all of these:** main's Image run green; the Kernel run on main green with `CONFIG_FS_ENCRYPTION` and that very kernel in the image (Debian's, which the image
test starts, does not prove ours); the Release workflow once with `kite-crypt` in it (a trial on a branch `wip/updates-…`, nothing published); both final audits passed. The first
day's steps for the encryption are in `docs/handover/encryption.md`: before anything of value is on the phone.
**The owner, 26 December 2026:** saved passwords in the browser: yes. Reporting WebKitGTK's fault to WebKit: no. **An idea for later:** a small weather and a calendar app; Home has
lines for both and shows none as long as nobody writes them.

| Branch, last commit | Hand-over | State and next step |
|---|---|---|
| merged | `review4.md` | 0507, 0508, uniLoader's patch, the start-up image and `s2mu004-typec.c` read by the main session on 25 December. The charging screen's run in QEMU comes with main's next Image run |
| merged | `media.md`, `audit-media.md` | independent audit merged (6 high, about 20 medium, all fixed) |
| merged | `calls.md`, `audit-calls.md` | independent audit merged (13 high, about 18 medium, all fixed); hold, second call, PUK built. For the shell: an answer button on the sign-in screen after a restart; its emergency pad shows `Line.emergency_note` |
| merged | `background.md` | second audit done and read by the main session; on the phone start with a link from Messages while Brave is paused |
| merged | `browser.md` | `kite-browser` is the only browser in the image (owner, 25 December 2026); numbers in `BROWSER.md` |
| merged | `shell.md` | the phone's own shell runs in the image: 71 of 72 checks (run 51768489490). Goes on on the same branch: seven small points from the pictures |
| merged | `kit.md` | scrolling solved: a glide paints 2.5 % of the window a frame. On the phone compare `kite-mobile/frames` with and without `KITE_STRIPS=0` (the way back) |
| merged | `audit-system.md` | both rounds; nothing open |

Five red `kite-update` checks in "KiteOS tests" on any branch: merge main (61a463d8).

Then, in this order:
1. Independent audits, at least two rounds for each area until one finds nothing serious (`AUDITS.md`). At the very end the two on the whole that the
   owner asked for: **function** and **fluidity** (`AUDITS.md`, "The last two"); no image for the owner before both have passed.
2. A full image: `gh workflow run image.yml -f upload=true` on main once Kernel is green; download it to a **new** `~/kiteos-a8`, check the
   sums. **The image in `~/kiteos-a8` now (49f8167) must not be flashed**: it lacks 0500 to 0508.
3. The first flash together with the owner, by `PREPARE-PHONE.md` (steps 1 to 4, unlocking and backup, need no image). OEM unlocking is not
   switched on yet; a SIM without a PIN is still wanted for the modem's tests. The development image shows the kernel's messages.
4. The ranked list for laptops is `desktop-lessons/RANKED.md`; bring it up to date with the shell's and the browser's lessons.
5. **The laptops' lessons: under way since 26 December, 03:10.** The session "Kite OS desktop audit and fixes" carries them out, up to its release v2026.12.20 (the owner asked for it themselves, it
   says; their words to us: "ask kite os desktop audit to implement all desktop-lesson ... unattended until release"). It reads this repository's main. Still ours: bring
   `desktop-lessons/RANKED.md` up to date when the final audits are merged and tell that session what is new.
6. Later: encrypted storage, updates on the phone, GPS (question below), the clean-up of the laptop (`~/a8-tools/CLEAN-UP.md`; never the phone's backup).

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
| Shell: home, Start, shades, lock, Task view, volume, power menu, share, first start | `wip/mobile-shell` | merged; `MOBILE-SHELL.md` |
| Phone, Messages, Contacts, Clock, calls | `wip/mobile-calls` | merged; `MOBILE-CALLS.md` |
| Settings, App Centre, Task Manager, Firewall, Drivers | `wip/mobile-system` | merged; `MOBILE-SYSTEM.md` |
| Files, Camera, Music, Video, Preview, Notes, Text, Terminal, Calculator, Screenshot, Recorder, Paint, Fonts | `wip/mobile-media` | merged; `MOBILE-APPS.md` |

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
As a copy in `kiteos/src` (git subtree of release 2026.12.18), changed here for the phone; later releases are merged with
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
6. Switching off with a charger in, and the charging screen: built on `wip/review4` (0507, `uniLoader-start-mode.patch`,
   `charging()` in the start-up image; `IMAGE.md`). To see on the phone: what S-Boot hands over (`kite.start=` on the command line).
8. Open question to the owner: Samsung's closed GNSS program in its own folder, and may it fetch assistance data?
