# The image

What is written to the phone, how it is made, and what is proven. The steps for the phone itself are in
[PREPARE-PHONE.md](PREPARE-PHONE.md).

## The parts

| Part | Made by | Goes to |
|---|---|---|
| `boot.img`: uniLoader, Linux, device tree, start-up image | `kernel/make-boot.sh` | BOOT (32 MiB) |
| `rootfs.img`: Debian 13, KiteOS, the phone's packages | `image/build-rootfs.sh` | USERDATA |

Nothing else on the phone is ever written, by the scripts or by the running system. The running system writes BOOT only
for a new kernel that somebody asked for: [UPDATES.md](UPDATES.md).

```
kiteos/          our copy of KiteOS with the phone's shell and apps (src), and how it is built for arm64
kite-os-patches/ what KiteOS itself needs changed, already in kiteos/src; for the owner to review for kite-os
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
   From the eighth failure on the phone switches itself off when nobody answers within a minute: in a pocket it would go on
   until the battery is empty. The fault screens do the same after ten minutes. Asking for the rescue mode does not count
   as a failed start.
   A new kernel with which three starts failed is replaced by the former one ([UPDATES.md](UPDATES.md)).
4. The rescue mode is a root shell over the USB cable (`telnet 172.16.42.1`). It opens only after a press on the phone
   (by itself on the development image). Whoever holds the phone and presses the button gets in: the owner's home is
   encrypted and shut then (`ENCRYPTION.md`), so this gives nobody more than TWRP does.
   On a phone that starts, but shows nothing useful: press Volume up again and again, from the kite on.
   From a running KiteOS, `sudo systemctl reboot --reboot-argument=recovery` starts TWRP, `=download` Download mode (0506).
5. `kite-phone-firmware.service` copies the phone's own firmware (below) and lets the drivers that waited for it look
   again, before the login screen.
6. First start: KiteOS's setup asks for country, network and account. There is no account and no password before.

## The start screen

Black, the kite, "KiteOS", a turning ring: one picture at one place from uniLoader to the sign-in (owner, 26 December 2026).
Its source is `image/start/kite.svg`; `image/start/make.py` makes of it, for the screen in `device.conf`, everything that shows it.

| From | Who draws it |
|---|---|
| Samsung's logo gives way | uniLoader, into S-Boot's framebuffer (`uniLoader-start-picture.patch`), without the ring. Words only for a fault and for the former kernel; black for the charging screen |
| Linux | nobody: `loglevel=2` keeps its messages off the screen, and `exynos7885-decon` leaves what is there until its first mode set |
| The start-up image | `kite-splash --start` (`kiteos/src/compositor/kite-wayfire/src/kite-splash.c`), a program of its own beside `init`. It keeps the console quiet, goes on with the next framebuffer when the real driver comes, and runs on when the system takes over |
| greetd starts the sign-in or the setup | the same program started by `kite-greeter-cage` or `kite-setup-cage`, then their compositor (`kite-cage`), which fades into the page |
| Switching off, restarting | `kite-picture-off.service`, `kite-picture-restart.service`: the same with "Switching off…", "Restarting…" |

- **Words under the name** (`WORDS` in `make.py`): whoever knows writes one word into `/run/kite/start`, e.g. `echo update > /run/kite/start`, "-" for none.
  The start-up image does for a long check, the first start, one after a failed start and a careful one; `kite-update-finish.service` for an
  update. When nobody says anything the screen does after a minute ("This is taking longer than usual…"), and after three minutes how to start again.
- **Nothing waits for it.** Whatever has to be read calls `title()` in `init`: `curtain()` ends the picture by force and gives the console the screen back.
  A picture that stands still without the ring means that Linux has not come up: hold Volume down + Power for 8 seconds.
- The image for tests has none of it, neither in uniLoader nor in the start-up image. plymouth is masked on phones.
- Tests: `tools/local start OUT` (pictures, uniLoader's code, kite-splash; a minute), `tests/boot/picture.py` (uniLoader and the phone's kernel in QEMU,
  the framebuffer looked at ten times a second), `tests/vm/film.py` (the whole start and switching off, frame by frame).

## Charging while switched off

A charger that is plugged into a phone that is off starts it, and switching off with a charger in is really a restart:
with 5 V on the port the PMIC does not let go when it is told to (Samsung's `sec_power_off()` knows, ours since 0507).

1. S-Boot has `androidboot.mode=charger` on its command line then. Its device tree, whose address it hands to what it starts, was
   dropped by uniLoader; now uniLoader looks into it and adds **`kite.start=charger`**, `normal` or `unknown` to Linux's command line
   (`uniLoader-start-mode.patch`). Nothing else is passed on: the rest has the phone's serial number in it.
2. `charging()` in `image/initramfs/init` shows the level and "Charging" (or "Full", "Too warm to charge" and so on) in large white
   letters on black, for ten seconds. Then the screen is off. A press of the power button shows it again; a second press while
   it is bright, or holding the button for two seconds, starts KiteOS. Volume up does the same, should the power button be the fault.
   Unplugged for three seconds: the phone switches off.
3. **When in doubt, KiteOS starts:** no word from S-Boot, no charger to be seen within ten seconds, no button found, or S-Boot had
   been told that the last restart was meant as one (`INFORM2`, readable in
   `/sys/module/exynos7885_pmu/parameters/start_inform2`).
4. No partition is mounted meanwhile, and no failed start is counted. Dark, the shell looks at the cable every ten seconds,
   without starting a program; the charger's driver looks at the battery as often anyway.

**What keeps the battery safe is not in this script.** Temperature zones, limits, time limit and the chip's watchdog are in the
charger's driver; it, the thermistor, the converter behind it, the gauge and the USB port's driver are built into the kernel
and need no firmware and no program. If Linux stops, the charger stops after 80 seconds.

Tested with made-up batteries only: `tests/test-charging.sh` (a PC), `tests/vm` (QEMU, with pictures), `tests/boot` (S-Boot's tree). The
phone has to show what S-Boot really hands over: `grep -o 'kite.start=[a-z]*' /proc/cmdline` and
`sudo dmesg | grep 'from S-Boot'`, after a restart, after switching on, and after both with a cable in.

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
(`/usr/lib/kite/phone/lock-partitions`). A new kernel unlocks BOOT for the moment it is written
(`boot-partition`, [UPDATES.md](UPDATES.md)). Memory cards and USB sticks are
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
172.16.42.1 only, with keys only. (Until the audit of 27 December nobody could have got in: NetworkManager leaves a gadget's adapter without an address,
and the Firewall let nothing in there. `86-kite-usb.rules` and `firewall/doors.d` in that package.) The key comes from `KITE_DEV_SSH_KEY` in a private build, or on the phone from
`sudo kite-dev-key file /media/.../key.pub`. The workflow never puts one in, and `image/pack.sh` refuses an image that
has one: what GitHub Actions makes can be downloaded by anyone.

**From this one to the usual one: `sudo kite-usual`** (FIRST-DAY.md, section 8), without erasing the phone and without a computer. What makes it a development image lies in two places. BOOT holds a start-up image that talks and opens its
rescue shell; the package `kite-boot-*` in the same image brings the *usual* one, byte for byte that of the usual image and of a release of this commit. `kite-usual` has `kite-kernel` write it, with all its checks, the copy of the
former one and the trial. When it has started the phone, `kite-usual.service` takes the keys, the cable's network, `kite-device-phone-dev` and `openssh-server` away; when it did not, the former one is put back as after any new kernel, and nothing is taken away.
Until then Settings does not offer that waiting kernel as a new one. By a computer it would be `flash.sh kernel` with the usual image of the same commit and `sudo dpkg --purge kite-device-phone-dev openssh-server`.
Tested in QEMU: `image.yml -f dev=true -f only=usual`.

## What is measured and proven

In QEMU, on every push (`tests/vm`: arm64, emulated, a made-up phone's storage, Debian's kernel instead of the phone's):

| Proven there | How |
|---|---|
| Start-up image finds KiteOS, fills the partition once, survives a second start | file system 9.8 GB from an image of 2.7 GB |
| Firmware and addresses are copied from SYSTEM, RECOVERY and EFS | made-up files, with a decoy beside the kernel's |
| The Android partitions are the same byte for byte after two starts; root cannot write to them; a memory card can be written | checksum over all of them |
| The first start page by page, sign-in with the PIN, Home, Start and its search, both shades, Phone, Messages, Settings, Task view, lock screen, a password question: the phone's own shell at 1080 x 2220, scale 3 | a finger and the keyboard on the screen; screenshots, looked at |
| Who wakes up while Home is in front, and what each program needs | the report, "At rest" |
| Power cut while the partition is filled; damaged files, noticed and repaired; the offer after three failed starts | the VM is killed in the middle, damage made with `debugfs` |
| "KiteOS was not found" and the rescue screen, with the volume buttons | screenshots |
| From power on to the sign-in nothing but the start screen, and until it is dark when it switches off | every frame of a film compared with it |
| No port open to the network, no account and no password before the setup | `ss`, `/etc/shadow` |

Also proven: the firmware search finds both files in Samsung's own BOOT and RECOVERY (A530FXXULCUK6) and in TWRP 3.6.2
and 3.7.0; the backup and flash scripts do what they say on a phone made of files (`tests/test-flash.sh`).

| Size | |
|---|---|
| `boot.img` | 19.0 MB of 33.6 (kernel 16.9, start-up image 1.9) |
| root file system | 2.25 GiB of files, 943 packages, `rootfs.img` 2876 MiB (Image 51771379069), with kite-browser and Brave; without Brave, as decided since, about 480 MB less |
| Memory in use, desktop idle, emulated | 530 MB of 3 GB |
| Running when idle | 18 system services, none of ours |

### The services
`gh workflow run image.yml --ref BRANCH -f only=services` (or some groups: `-f only=services:wifi,cards`; several runs go side by side). Not in the ordinary run: all of it
takes three hours, one group half an hour to an hour after a quarter of an hour of building, so start one run for each. Its machine has stand-ins from Debian (`tests/vm/services/setup.sh`), and each of KiteOS's programs with a window runs in `tests/mobile/probe.py`, so
that the finger finds a control by its name. The world around the phone is `guest/world.sh`.

| Group | The real service | Behind it |
|---|---|---|
| `wifi` | NetworkManager, wpa_supplicant | three radios of `mac80211_hwsim`; hostapd as the router: a password, WPA3, hidden, open, a name for work; the phone has no other way out |
| `vpn` | WireGuard, OpenVPN | servers in the router's part of the machine |
| `hotspot` | `kite-hotspot`, dnsmasq, the firewall | a stranger's device that joins and goes to the internet through the phone |
| `bluetooth` | BlueZ, obexd, PipeWire | BlueZ's emulated air, a phone and headphones of Google's Bumble (`guest/peer.py`) |
| `cards` | UDisks, GVfs, `kite-storage` | QEMU's SD slot (a real `mmcblk0`), sticks that come and go |
| `mobile` | ModemManager, our daemon **and our driver** | the modem in software of `chips/samsung-sipc`, which refuses when it is told to |
| `shares` | GVfs, CUPS, git | Samba, sshd, a repository behind a token, a printer that says on the network that it is there |
| `rest` | Xwayland, UPower, the index, rsync | two old X11 programs, a battery that pretends (`test_power`) |
| `keys` | gnome-keyring, PAM, the encrypted home | a password kept on the first day, still there after another PIN |

**Not proven, because only the phone can tell:** that S-Boot starts this image, everything about the phone's own drivers,
the memory for the kernel's last messages over a restart (its address worked on a twin tablet), the rescue shell over
USB, the volume buttons in the start-up image, sizes on the real screen, and that TWRP writes as the scripts expect.

## Where KiteOS comes from

From our own copy, `kiteos/src`: KiteOS 2026.12.24 (git subtree) with the eight patches of `kite-os-patches/` in it and the
phone's shell and apps in `packages/kite-mobile`. `kiteos/build.sh native` builds what is compiled (the compositor, its
plug-ins, Qt's look), `kiteos/build.sh apps` the programs; the workflow keeps the two apart, so a changed page does not
compile the compositor again. Both work on a copy in `work/`, because they delete packages and raise versions.
Raise `PHONE_REVISION` in `kiteos/version.conf` with every image that somebody gets. A new release of KiteOS comes in with
`git subtree pull` and a new `KITEOS_TAG`. `kite-os-patches/` stays as the list of what to offer to kite-os; 0002 and 0007 mend
faults there. The first image made for the test of the hardware (49f8167) was still KiteOS's tablet layout.

## Not done

- The system itself is not encrypted, only the owner's home: [ENCRYPTION.md](ENCRYPTION.md) lists what stays readable.
- Sleep (off until the kernel's part is ready: `sleep.conf.d` in the device package).

The notification light: this phone has one, red, green and blue, in the upper edge beside the front cameras. Samsung's user manual for the SM-A530F draws it ("LED indicator", device layout) and says what it is for: "when you charge the battery, when you have notifications" (Settings > Display). In its kernel it is there, too (`s2mu004_led` in Samsung's device tree of every A530F, also in the stock kernel of March 2026,
with currents of its own). The charger's chip drives it. It blinks blue for what came while the screen was dark (`phoneshell/missed.py`, the LED `s2mu004:missed`, Samsung's own
rhythm: half a second in five and a half), by itself, also asleep; off with Settings > Notifications.
