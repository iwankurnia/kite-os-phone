# Starting on computers without UEFI (legacy BIOS / CSM)

Tested on 2026-12-01 (test suite and a boot matrix on a stand-in ISO; see
"State"). Not yet built into a full ISO or run by the GitHub VM test.

## What was changed

- `live/auto/config`: `--bootloaders "grub-pc,grub-efi"` (Secure Boot setting untouched).
- `kite-base.list.chroot`: `grub-pc-bin` (GRUB's BIOS files). Not `grub-pc`:
  it and `grub-efi-amd64` conflict (checked in their control files).
- `bootloaders/grub-pc/config.cfg`: on BIOS load `vbe` and `vga`; on UEFI the
  same modules in the same order as before.
- `partition.conf`: `defaultPartitionTableType` removed, so Calamares picks
  GPT on UEFI and MBR on BIOS (its source: `PartitionActions.cpp`). With
  "gpt" forced, "Erase disk" on BIOS makes a GPT with no BIOS boot partition.
- Hook `0750-kite-bios-grub.hook.chroot` puts `grub-pc_*.deb` in
  `/usr/share/kite/bios`; installer step `shellprocess@kite-bios` runs
  `installer/bios-grub` before Debian's `bootloader-config`: on BIOS only it
  installs that package (dpkg removes grub-efi-amd64 itself) and records the
  disk in debconf (`grub-pc/install_devices`); `finish-install` removes the copy.
- `tests/vm/kitevm.py`: `--bios` (SeaBIOS, no pflash) and `--stick` (ISO as a
  USB stick). `tests/vm/ci-vm-test.sh`: installer steps moved into functions,
  UEFI checks added, then stick menus (UEFI, Secure Boot) and a BIOS part
  (stick menu, GRUB starts Linux, install, installed system).
- New `tests/test-bios.sh`.

## State (2026-12-01, tested; not yet built into a full ISO)

**Static checks and test suite** (Debian 13 container, tree rebuilt from git):
- `bash -n` and shellcheck clean on every touched shell file (one SC2115 in
  `tests/test-bios.sh` fixed); `python3 -m py_compile tests/vm/kitevm.py` passes.
- `tests/test-bios.sh`: 44 passed, 0 failed.
- `tests/run-all.sh` with `tests/test-bios.sh` added after `tests/test-hardware.sh`:
  62 shell scripts linted; system 419, hardware 110, bios 44, storage 42, all
  passing. System is 419 rather than 427 because this container skips four
  checks (swap file on overlayfs, plymouth-themes, xfce4-settings, tmpfs mount);
  the base commit f9ed134 gives the same 419 in the same container.

**Boot matrix, proved** (QEMU 10 in software, no KVM; OVMF; SeaBIOS). The ISO
was a stand-in built with live-build's own `binary_grub-pc`, `binary_grub_cfg`,
`binary_grub-efi`, `binary_bootloader_splash` and `binary_iso` stages from this
tree, with the project's binary hook, Debian's real signed kernel
(6.12.118+deb13) and a tiny initramfs that reports the firmware on the serial
line. Its UEFI loaders are Debian's signed ones, checked byte for byte:
`EFI/boot/bootx64.efi` = `shimx64.efi.signed`, `grubx64.efi` =
`gcdx64.efi.signed`, in `efi.img` and in the ISO tree. Layout: protective MBR
(GRUB's `boot_hybrid.img`) + GPT whose second partition is an EFI System
partition; El Torito has a BIOS and a UEFI entry.

| Case | Firmware | As | Menu | Kernel + initramfs |
|---|---|---|---|---|
| Secure Boot | OVMF secboot, Microsoft keys (`OVMF_VARS_4M.ms.fd`) | CD | themed menu | started, `firmware=uefi` |
| Secure Boot | same | USB stick | themed menu | started, `firmware=uefi` |
| UEFI, no Secure Boot | OVMF | CD | yes | started, `firmware=uefi` |
| UEFI, no Secure Boot | OVMF | USB stick | yes | started, `firmware=uefi` |
| BIOS | SeaBIOS | CD | yes | started, `firmware=bios` |
| BIOS | SeaBIOS | USB stick | yes | started, `firmware=bios` |
| Control: base f9ed134 | OVMF secboot, Microsoft keys | CD | yes | started, `firmware=uefi` |

Under Secure Boot GRUB prints `error: prohibited by secure boot policy.` once
before the menu, with the hybrid ISO and with the base one alike: an `insmod`
of a module that is not built into Debian's signed GRUB. Harmless and not new.

The earlier failures were the rig's: an unsigned loader, then a dynamically
linked busybox in the stand-in initramfs (it needs `busybox-static`), then OCR
reading "KiteOS" as "Kiteds".

Earlier in the same work (before the pause): the themed 800x600 menu through
the video BIOS on graphics cards GRUB has no driver for (vmware-svga, ati-vga,
cirrus-vga), and `dpkg -i grub-pc_*.deb` replacing grub-efi-amd64 while keeping
`/etc/default/grub`.

**Still unproved**
- A full ISO build (`build.sh`) and the GitHub VM test with its new BIOS part
  (install on SeaBIOS, installed system starting): not run. They prove the
  hook `0750`, `installer/bios-grub` against real debconf, and that
  `dpkg-reconfigure grub-pc` reports "grub-install success" unattended.
- Real hardware: the Chromebook (UEFI, no Secure Boot) and the Lenovo (UEFI,
  Secure Boot on) with the hybrid stick; an old BIOS-only computer.
- Battery cost: none expected, as nothing runs after boot (BIOS installs only
  gain a different GRUB package); not measured.

**Shared-file edits the main checkout still needs**
- `tests/run-all.sh`: add the line `tests/test-bios.sh` after `tests/test-hardware.sh`
  (done in this tree).
- `docs/HANDOFF.md`: "Not covered" no longer lists computers without UEFI
  once the full ISO run passes; `docs/INSTALL.md`/`USING.md`: nothing drafted.
- No change needed in `build.sh`, `kite-power` (its `locked_down()` returns
  False without the EFI variable, read in the source) or any `DEBIAN/control`.

Known limit to keep in mind: the stick's protective MBR has no active
partition, which some old BIOSes refuse to start from.
