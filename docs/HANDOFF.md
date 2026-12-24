# Hand-off

## State, 24 December 2026
Only the skeleton exists. The kernel port has been imported and sorted into layers; **there is no assembler or
build script yet, nothing has been compiled, and the phone has not been touched.** Stopped because the owner
restarted the laptop.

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

## Proposed, not yet confirmed by the owner
kite-os is taken from a pinned commit instead of being forked in here (the 21 December decision said "fork"),
because it changes daily (about 90 commits in the four days to 2026.12.16).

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

## Next steps
1. `kernel/assemble.sh <device>`: unpack 7.3.11; apply `kernel/patches`, `socs/<soc>/patches`, device patches;
   copy every `overlay/`; copy the device's chips and its own drivers to `drivers/kite/<name>` with a generated
   Kconfig and Makefile; copy `dts/*.dtsi` and include them from exynos7885-jackpotlte.dts; merge the configuration
   (base, SoC, chips, device). It replaces the port's `mainline/overlay.sh`. Needs a `device.conf` (SoC, chips, DTB,
   boot offsets), not written yet.
2. A check that fails when a requested SoC, chip or device option is missing from the final .config.
3. GitHub Actions: cross build with ccache, then uniLoader and boot.img as artifacts.
4. With a green build, parallel tracks: modem driver and daemon; sleep and power; Debian 13 arm64 image with KiteOS
   and flashing steps; call sound, headset and earpiece; review of the imported drivers and a smaller configuration
   (the base still carries Waydroid, server networking and debugging options).
5. Phone preparation list for the owner: back up EFS, modem and PARAM **before anything else is flashed**.
