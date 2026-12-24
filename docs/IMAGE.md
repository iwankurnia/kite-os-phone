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
2. It finds the partition called USERDATA on the built-in storage (never on a memory card), checks its file system,
   and on the first start makes it as large as the partition.
3. It counts starts that do not reach the login screen (`kite-boot-ok.service` clears the count). After a failed one it
   copies the kernel's last messages (pstore) to `/var/lib/kite/boot/logs`, five at most. After three it offers the
   rescue mode. Every fault is a screen in plain words with two choices, on the volume buttons.
4. The rescue mode is a root shell over the USB cable (`telnet 172.16.42.1`). It opens only after a press on the phone
   (by itself on the development image). Whoever holds the phone and presses the button gets in: the storage is **not
   encrypted**, so this gives nobody more than TWRP does.
5. `kite-phone-firmware.service` copies the phone's own firmware (below) and lets the drivers that waited for it look
   again, before the login screen.
6. First start: KiteOS's setup asks for country, network and account. There is no account and no password before.

## Firmware and addresses

Samsung's firmware is in no file of this repository and in no image. `/usr/share/kite/device/firmware.conf` says what
to take from the phone:

- Wi-Fi, Bluetooth and sound: from SYSTEM (`vendor/etc/wifi`, `vendor/firmware`), where Samsung's Android 9 has them.
  This model has **no VENDOR partition**, unlike the port's notes say; one is used if there is one.
- The processor's and graphics chip's frequency control (`exynos7885_acpm_fvp.fw`) and the sensor hub: Samsung builds
  them **into its kernel**. They are found in the kernel on RECOVERY by their first bytes and accepted by checksum.
  Without the first there is no graphics acceleration.
- The Wi-Fi and Bluetooth addresses: from EFS, to `/var/lib/kite/device/efs`, readable by root only.

A partition is set read-only in the kernel (`blockdev --setro`) and that is checked before it is mounted, with
`ro,noload`: ext4 otherwise writes its journal back even when mounted read-only. `/efs`, where the drivers look, is a
link to the copy. `sudo /usr/lib/kite/phone/firmware status` shows what is there.

## What can be written

The kernel refuses writes to every partition of the built-in storage except KiteOS's own (USERDATA): the start-up image
sets that before it checks or mounts anything, and a udev rule sets it again when one appears or was opened for writing
(`/usr/lib/kite/phone/lock-partitions`). A kernel update has to unlock BOOT for itself. Memory cards and USB sticks are
left alone. What this cannot stop is root writing to the whole disk, `/dev/mmcblk0`, by its place.

## The development image

`KITE_DEV=1` adds `kite-device-phone-dev`: the phone is a network adapter on the USB cable, and ssh listens on
172.16.42.1 only, with keys only. The key comes from `KITE_DEV_SSH_KEY` in a private build, or on the phone from
`sudo kite-dev-key file /media/.../key.pub`. The workflow never puts one in, and `image/pack.sh` refuses an image that
has one: what GitHub Actions makes can be downloaded by anyone.

## What is measured and proven

RESULTS

## Not done

- Encrypting the storage. Everything on a lost phone can be read. It needs a way to type the password in the start-up
  image and a look at the speed on this processor.
- Updating the kernel from the running phone: `kite-kernel-*` holds modules and kernel, but only `flash.sh kernel`, from
  TWRP, writes BOOT.
- KiteOS updates on the phone (`kite-os-patches/README.md`).
- The notification light, and sleep (off until the kernel's part is ready: `sleep.conf.d` in the device package).
