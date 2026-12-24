# The image

What is written to the phone, how it is made, and what is proven. The steps for the phone itself are in
[PREPARE-PHONE.md](PREPARE-PHONE.md).

## The parts

| Part | Made by | Goes to |
|---|---|---|
| `boot.img`: uniLoader, Linux, device tree, start-up image | `kernel/make-boot.sh` | BOOT (32 MiB) |
| `rootfs.img`: Debian 13, KiteOS, the phone's packages | `image/build-rootfs.sh` | USERDATA |

Nothing else on the phone is ever written, by the scripts or by the running system.

```
kiteos/          the KiteOS release the phone runs (version.conf), fetched and built for arm64
kite-os-patches/ what KiteOS itself needs changed; for the owner to review for kite-os
packages/        kite-device-phone (every phone), kite-device-phone-dev (development only)
devices/*/package/   kite-device-<maker>-<codename>: one phone
image/           packages.list, the start-up image, the root file system, its checks
tools/flash/     backup.sh, flash.sh
tests/           the scripts' own tests, and the VM
```

The *Image* workflow builds all of it on GitHub's arm64 runners, in Debian 13 containers. KiteOS's packages and the
kernel (from the *Kernel* workflow) come from the cache when nothing in them changed.

## Starting

1. S-Boot starts uniLoader, uniLoader Linux with the start-up image (`image/initramfs/init`, one busybox script).
2. It finds the partition called USERDATA on the built-in storage (never on a memory card), checks its file system, mounts
   it, and on the first start makes it as large as the partition. That is done while it is mounted: the kernel does it
   through the file system's journal, so a battery that gives up in the middle costs nothing and the next start goes on.
3. It counts starts that do not reach the login screen (`kite-boot-ok.service` clears the count). After a failed one it
   copies the kernel's last messages (pstore) to `/var/lib/kite/boot/logs`, five at most. After three it offers the
   rescue mode. Every fault is a screen in plain words with two choices, on the volume buttons.
   **After two failed starts the third is a careful one:** without Samsung's firmware, and so without Wi-Fi, Bluetooth, sound
   and the graphics chip, and without the drivers in the device package's `careful.conf` (cameras, sensors, modem). A driver
   that stops the phone would otherwise do so each time. The desktop is drawn by the processor then, slowly; after signing
   in a notice says why. The start after it tries everything again. `kite.careful` on the kernel's command line does the same.
4. The rescue mode is a root shell over the USB cable (`telnet 172.16.42.1`). It opens only after a press on the phone
   (by itself on the development image). Whoever holds the phone and presses the button gets in: the storage is **not
   encrypted**, so this gives nobody more than TWRP does.
   On a phone that starts, but shows nothing useful: press Volume up again and again, from uniLoader's letters on.
   From a running KiteOS, `sudo systemctl reboot --reboot-argument=recovery` starts TWRP, `=download` Download mode (0506).
5. `kite-phone-firmware.service` copies the phone's own firmware (below) and lets the drivers that waited for it look
   again, before the login screen.
6. First start: KiteOS's setup asks for country, network and account. There is no account and no password before.

## Firmware and addresses

Samsung's firmware is in no file of this repository and in no image. `/usr/share/kite/device/firmware.conf` says what
to take from the phone:

- Wi-Fi, Bluetooth and sound: from SYSTEM (`vendor/etc/wifi`, `vendor/firmware`), where Samsung's Android 9 has them.
  This model has **no VENDOR partition**, unlike the port's notes say; one is used if there is one.
- The processor's and graphics chip's frequency control (`exynos7885_acpm_fvp.fw`): Samsung builds it **into its
  kernel**. It is found in the kernel on RECOVERY by its first bytes and accepted by checksum. Without it there is no
  graphics acceleration. The sensor hub's firmware is there too and stays there: the hub has its own copy (`SENSORS.md`).
- The Wi-Fi and Bluetooth addresses: from EFS, to `/var/lib/kite/device/efs`, readable by root only.

A partition is set read-only in the kernel (`blockdev --setro`) and that is checked before it is mounted, with
`ro,noload`: ext4 otherwise writes its journal back even when mounted read-only. `/efs`, where the drivers look, is a
link to the copy. `sudo /usr/lib/kite/phone/firmware status` shows what is there.

## What can be written

The kernel refuses writes to every partition of the built-in storage except KiteOS's own (USERDATA): the start-up image
sets that before it checks or mounts anything, and a udev rule sets it again when one appears or was opened for writing
(`/usr/lib/kite/phone/lock-partitions`). A kernel update has to unlock BOOT for itself. Memory cards and USB sticks are
left alone. What this cannot stop is root writing to the whole disk, `/dev/mmcblk0`, by its place.

## Getting it to the phone

*Actions > Image > Run workflow* on main with "Keep the images for a day" ticked, or
`gh workflow run image.yml -f upload=true`; then `gh run download <id> -n image-samsung-jackpotlte -D ~/kiteos-a8`.
**Only after the Kernel workflow of that commit has finished**: the boot image takes the kernel from the newest one in the
cache. `kernel/inputs.sh` sums up what a kernel is made of, and the run stops when the one in the cache is not that of its
commit. `kite-image.conf` names the kernel's commit and `flash.sh` shows it. An artifact loses the scripts' permission to
run, so the guide starts them with `bash`.

The folder has the two images, their checksums, `backup.sh`, `flash.sh` and PREPARE-PHONE.md. The repository is public,
so for that day anyone can download it: there is no firmware, key or account in it (`image/check-rootfs.sh` stops the
build otherwise).

## The development image

**Take this one for the first start on a real phone.** The kernel's messages are on the screen from its first second; in the
normal image a kernel that stops early leaves an empty screen, and its last words can only be read by a later start that
gets further. The rescue shell opens by itself when a start fails.

`KITE_DEV=1` adds `kite-device-phone-dev`: the phone is a network adapter on the USB cable, and ssh listens on
172.16.42.1 only, with keys only. The key comes from `KITE_DEV_SSH_KEY` in a private build, or on the phone from
`sudo kite-dev-key file /media/.../key.pub`. The workflow never puts one in, and `image/pack.sh` refuses an image that
has one: what GitHub Actions makes can be downloaded by anyone.

## What is measured and proven

In QEMU, on every push (`tests/vm`: arm64, emulated, a made-up phone's storage, Debian's kernel instead of the phone's):

| Proven there | How |
|---|---|
| Start-up image finds KiteOS, fills the partition once, survives a second start | file system 9.8 GB from an image of 2.7 GB |
| Firmware and addresses are copied from SYSTEM, RECOVERY and EFS | made-up files, with a decoy beside the kernel's |
| The Android partitions are the same byte for byte after two starts; root cannot write to them; a memory card can be written | checksum over all of them |
| Setup, account, login page, desktop, app list, quick settings, Settings at 1080 x 2220, scale 2.5, tablet layout, on-screen keyboard | screenshots, looked at |
| Power cut while the partition is filled; damaged files, noticed and repaired; the offer after three failed starts | the VM is killed in the middle, damage made with `debugfs` |
| "KiteOS was not found" and the rescue screen, with the volume buttons | screenshots |
| No port open to the network, no account and no password before the setup | `ss`, `/etc/shadow` |

Also proven: the firmware search finds both files in Samsung's own BOOT and RECOVERY (A530FXXULCUK6) and in TWRP 3.6.2
and 3.7.0; the backup and flash scripts do what they say on a phone made of files (`tests/test-flash.sh`).

| Size | |
|---|---|
| `boot.img` | 19.0 MB of 33.6 (kernel 16.9, start-up image 1.9) |
| root file system | 2.1 GiB, 906 packages; Brave is 480 MB of it; 649 MB to download |
| Memory in use, desktop idle, emulated | 530 MB of 3 GB |
| Running when idle | 18 system services, none of ours |

**Not proven, because only the phone can tell:** that S-Boot starts this image, everything about the phone's own drivers,
the memory for the kernel's last messages over a restart (its address worked on a twin tablet), the rescue shell over
USB, the volume buttons in the start-up image, sizes on the real screen, and that TWRP writes as the scripts expect.

## Building from kiteos/src instead

`kiteos/src` is this project's own copy of KiteOS. Until the change below the image is built from the pinned public
release, which is what the first test on the phone should run. To switch:

1. Apply **all eight** patches to the copy, once, and commit: `for p in kite-os-patches/*.patch; do git apply
   --directory=kiteos/src "$p"; done` (they apply without a change to the copy imported on 24 December). 0003 to 0008 are
   the phone's screen and layout, 0002 keeps shared libraries where they are on arm64, 0001 keeps `kite-update` to
   arm64. Keep the folder `kite-os-patches/` as the list of what to offer to kite-os; 0002 and 0007 mend faults there.
2. `kiteos/source.sh`: copy `kiteos/src/` to the folder it is given instead of cloning and patching. It must stay a copy:
   `kiteos/build.sh` deletes packages in it and changes versions. `image/build-rootfs.sh` takes the image's hooks from
   the same folder (`KITEOS_SRC`), so nothing changes there.
3. `kiteos/version.conf`: the repository and commit go; `KITEOS_TAG` (shown in Settings > About, and in
   `kite-image.conf`) becomes our own version, and `PHONE_REVISION` counts on.
4. `kite-mobile`: add it to `keep` in `kiteos/build.sh` if it lives in `kiteos/src/packages`, or put it in `packages/`,
   where `image/build-packages.sh` picks it up by itself. Then name it in `OURS` in `image/build-rootfs.sh` (only for
   the first case) and in the list of `image/check-rootfs.sh`.
5. The caches need nothing: the workflow's key covers all of `kiteos/`.

## Not done

- Encrypting the storage. Everything on a lost phone can be read. It needs a way to type the password in the start-up
  image and a look at the speed on this processor.
- Updating the kernel from the running phone: `kite-kernel-*` holds modules and kernel, but only `flash.sh kernel`, from
  TWRP, writes BOOT.
- KiteOS updates on the phone (`kite-os-patches/README.md`).
- The notification light, and sleep (off until the kernel's part is ready: `sleep.conf.d` in the device package).
