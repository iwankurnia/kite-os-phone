# Hand-over: updates on the phone

Branch `wip/updates`, 25 December 2026. What it does and how to come back: [../UPDATES.md](../UPDATES.md). **Nothing has run on a phone; no release and no draft
exists; there is no key.**

## Where things are
| | |
|---|---|
| Writes BOOT, the only one | `packages/kite-device-phone/usr/lib/kite/phone/boot-partition` (dash and busybox), place in `devices/*/package/usr/share/kite/device/boot.conf` |
| Decides, keeps, remembers | `packages/kite-device-phone/usr/sbin/kite-kernel`; `kite-boot-ok.service` calls `kite-kernel started` |
| Puts the former one back | `image/initramfs/init`: `new_kernel()`, `put_back()` |
| Second kernel, volume down | `devices/samsung-jackpotlte/boot/uniLoader-second-kernel.patch`, `kernel/second-kernel.py`, `SECOND=` in `kernel/make-boot.sh` |
| Packages | `image/build-packages.sh`: `kite-kernel-<device>-<date>` (modules), `kite-boot-<device>` (`KITE_BOOT_IMAGE`) |
| KiteOS's packages | `kiteos/src/packages/kite-system/usr/bin/kite-update` |
| Release | `.github/workflows/release.yml`, `tools/release/` |
| Screens | `phonesettings/pages/updates.py`, `kernel.py`; `phonestore.py` |

## For whoever merges
- The name of a kernel changed: `7.3.11-jackpotlte-kite20261225.1404` (UTC, `kernel/build.sh`). A kernel in the cache from before cannot be packed: Kernel first, then Image.
- `wip/encryption` changes the same `mke2fs` line of `image/build-rootfs.sh`: keep both, `-O encrypt,^orphan_file,^metadata_csum_seed`. Its `crypt/out/*.deb` wants a cache step in
  `release.yml`, too, and `kite-crypt` in the list of `tools/release/build.sh`.
- `wip/kiteos-18` brings a newer `kite-update`: ours is changed in `all_releases`, `plan`, `Downloads`, `recover`, `main`, `finish`.
- `Release` can only be started by hand once the file is on main.

## Proven, and by what
| Run | Shows |
|---|---|
| Updates 51776767114 | `kite-kernel` and `boot-partition` on a loop device, with Debian's tools and with busybox; `kite-update` with real packages; release beside release; signing |
| Kernel boot 51774021309 | uniLoader in QEMU with two real kernels: the button, no button, a register that reads as nothing, no second kernel, a damaged one |
| Kernel 51773080865 | fits: one kernel 17.5 MB, with a second one 25.7 (each start-up image 1.9 more, so about 29.5 of 33.5) |
| Image 51775220292 | 67 of 67 in QEMU: switched off while BOOT is written, three failed starts, volume down, a good start, back by hand; EFS, RECOVERY, SYSTEM the same byte for byte |
| Image 51779104986 | the same with the phone's own shell from main: everything about updates good again, the questions readable. **Red**, 88 good and 2 not: "a swipe up leads Home again" and "a tap in the dock opens messages". Not looked into here; main's own run 51775175869 fails another of the shell's touch checks |
| Release 51779939397 | the files of a release (28 MB), and a second build beside the first: every file the same |
| On the laptop, `tools/local` | lint, unit, 272 screens, `does` (the new controls among them), KiteOS's `system` and `storage`. One finding, in the shell's `shell-notes` at 160 % text ("Set to always run", contrast 3.78): not this track's. Not run after the last merge: touch, typing, soak, perf, the other KiteOS suites |

## Only the phone can tell
- That S-Boot loads an image of 29.5 MB as it does one of 19. The first release has no second kernel, the second one has. **Try that one with a computer beside the phone.**
- The register of the buttons in uniLoader (0x11cb0064, from Samsung's source), and that holding Volume down through a restart means nothing to S-Boot.
- How long the second kernel takes to unpack with the processor's caches off: some seconds, estimated.
- That TWRP 3.6.2 opens our root file system and "Install Image" writes BOOT from it. **Try this once on the first day, before any kernel is written from the phone:** it is the last way back that needs no computer.
- BOOT's number in the storage (noted at the first good start), the speed of the write, the gauge in the start-up image.

## Audit of the track's own work
High: (1) with the writer killed while the phone went on, BOOT could hold half a kernel and the phone advised a restart; now it is looked at first, and the status says "damaged" until then. (2) ext4's
`orphan_file` would have kept TWRP from writing to the root file system after a crash, just when it is the way back; the image goes without it. Medium: a disk that stayed busy left a record that blocked the next try;
the former kernel could not be put back for good from the start-up image once the new one had started KiteOS (a screen that stays black); the questions of the start-up image stood between the kernel's messages, every line twice; a name of a kernel that did not change
between builds would have let modules of one be loaded by another. Low: closing Settings could have ended the program between two steps; Debian's busybox has no `flock`.

Open: an independent round, above all over `boot-partition`, `exchange()` and `put_back()`. A phone on the development image gets the normal kernel only with a release made from a later commit.
