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
