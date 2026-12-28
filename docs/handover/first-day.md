# The first day on the phone (28 December 2026)

KiteOS 2e401817d (first-start image) **started at the first try and got to Home**: kernel, screen, touch, storage, Wi-Fi, setup, encryption.
Stopped by the owner at about 13:00; go on here. Nothing on the phone is of value yet.

## State of the phone
- TWRP 3.6.2 in RECOVERY (it does start on generation M). BOOT: our kernel 7.3.11-…20261228.0045. USERDATA made larger by hand in the rescue mode: 24.3 GB.
- The laptop's key is in `/etc/kite/dev-keys`: `ssh -i ~/.ssh/kite_a8 root@172.16.42.1` over the cable, also at the PIN page. `sudo kite-dev-key clear` ends that.
- `/etc/systemd/journald.conf.d/90-first-days.conf`: the log is saved every 5 s. **To be taken away again.**
- `/var/lib/kite/try/libgallium-…so`: Mesa with the G71's number corrected; taken out of use, delete it with the new kernel.
- Backup of the phone: two copies (laptop and USB stick), sums checked. Never replace them.

## What was found
| Fault | Cause | State |
|---|---|---|
| `adb` offline in TWRP | its adbd wants functionfs, its kernel has only Samsung's own adb function: no setting helps | backup and installation from a USB stick: `tools/flash/stick-backup.sh`, `stick-install.sh` (a hub or an adapter, Mount > USB-OTG, `sh /usb*/k`). PREPARE-PHONE.md still says adb |
| "Disk is full" | `CONFIG_BLK_DEV_WRITE_MOUNTED` missing (allnoconfig): resize2fs "Device or resource busy". The image's test starts Debian's kernel and could not see it | mended on the phone; in the kernel on the branch |
| Battery temperature unreadable, charger's driver never starts | `sec-thermistor`: no `.visible` in its hwmon_ops, probe fails with -22; s2mu004-charger waits for it. **The charging is whatever S-Boot left: never alone** | on the branch, untried |
| Everything slow | Mesa knows the G71 as 0x6000, this one says 0x60a0: llvmpipe. With the number corrected: "Mali-G71 (Panfrost)", sign-in and Home drawn rightly | on the branch (0516) |
| The whole phone stood still some minutes after that | not proved. Suspects: GPU speeds above 845 MHz that we had added (the firmware's voltages are unreadable: "DVFS domain 4: no voltages"); DECON importing the GPU's scattered buffers ("swiotlb buffer is full") | both off on the branch (0515). Begin with `max_freq` 343000000 in /sys/class/devfreq and go up in steps |
| Touch stops after some minutes, all else goes on | the s6sy761 no longer answers on I2C; why is not known. Off and on again brings it back | the branch asks it every 2 s and gives it a power cycle |
| No sound; 60 restarts a second flood the log | the stream runs at about 135.2 kHz instead of 48: as if AUDIF were divided by 17, not 49, though its register keeps 48 (clk_get_rate). PipeWire sees an underrun each time | open. The branch's last commit has /dev/mem: try CMU_DISPAUD (0x14800000), DIV 0x1800, while a tone plays |
| "failed to get VBUS" (s2mu004-usbpd) | waits for the charger's driver | should go with it |

## Next
1. Branch `wip/kernel-first-days` (Kernel 52234819104; its last commit is for these days only). When green: `gh workflow run image.yml --ref wip/kernel-first-days -f dev=true -f upload=true -f only="second_start #first-days"`, take boot.img and the modules from it, ask the owner, write it with `kite-kernel`.
2. Battery temperature first (DRIVER-REVIEW.md, test 1), then charging, then the graphics at 343 MHz, then sound.
3. Then FIRST-DAY.md from step 1. The first commit of the branch goes to main when it has been seen to work; PREPARE-PHONE.md gets the way over the stick.

From the desktop's session (28 December): KiteOS 2026.12.26 has patches 42 and 43 for Wayfire and mends in Files; **Notes with git can lose work when two devices sync**, ours too: wait for 2026.12.27.
