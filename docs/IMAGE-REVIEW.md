# Independent review: what is written to the phone

25 December 2026, on branch `wip/review`: the backup and flash scripts, the guide, the start-up image, the root file system's build
and checks, the phone's packages and the Image workflow. The reviewer wrote none of it. **Read, and tried on made-up phones
(files, and QEMU); nothing has touched a real one.** TWRP 3.6.2 for this model was taken apart and compared with what the
scripts expect of it; it was not started.

## May the owner follow the guide?

**Yes, all of it, on two conditions:** the image is built from main after these changes are merged (none that was built
before), and the owner accepts what step 5 ends for good (Knox) before starting it.

| Steps | |
|---|---|
| 1, 2, 4 | Yes, today. They change nothing on the phone but its accounts |
| 3 | Yes, once the photos have been looked at on the laptop. It erases the phone |
| 5, 6 | Yes, with Samsung's firmware downloaded first. Whether TWRP starts on generation M is not known; if not, only RECOVERY has changed |
| 7, 8 | Yes, with the new image and a backup that ended with "Done" in two places. The first start may well fail; that breaks nothing |
| 9 | Not alone, not overnight, nothing private on the phone |

## Can it write anywhere else?

| Case | Result |
|---|---|
| Another model, two phones, a phone running Android, an emulator | refused before anything is asked |
| Partition renamed, moved, or its link pointing elsewhere | refused: the link, the kernel's own name and the size must agree, and they are looked up again before writing |
| A memory card with partitions of the same names | cannot be hit: only `mmcblk0`; the start-up image asks the kernel whether a disk is a card |
| Wrong folder, damaged or wrong file, image too large | refused: checksums, "ANDROID!" at the start of BOOT, size |
| Backup of another phone, damaged, or not complete | refused (the last one since this review) |
| Cable pulled, laptop's disk full or asleep | stops; BOOT is written last, so the phone starts as before until the end; run it again |
| Battery | refused under 40 %. Empty while BOOT is written: that partition is broken, TWRP and Download mode are not |
| Running system | EFS, RADIO, SYSTEM and all others are locked in the kernel before anything is mounted; proven in the VM, for root too |

What the locks do not stop: a person or a program with root rights that writes to the whole disk `/dev/mmcblk0`. KiteOS's Files offers
nothing of that kind for the disk the system is on. The backup is the answer to that, which is why it must be kept.

## Fixed

| | Fault | Consequence | Commit |
|---|---|---|---|
| High | The image took the newest kernel in the cache, whatever its age, and called it by the new commit | faults mended yesterday go on the phone today, unseen | b0c34ca |
| Medium | A backup that stopped on the way counted as whole when six partitions were in it; a damaged one led to "make a new one" | a loss noticed when it is needed; Samsung's BOOT replaced by ours in the backup | a3d478a |
| Medium | Reading back after writing could be answered from the phone's memory | a bad write called good | f6b7644 |
| Medium | The partition was filled without a journal | a cable pulled on the first start could cost the installation | 6fff5da |
| Medium | The guide's commands did not run (an artifact loses the scripts' permission); nothing about what to do when the phone shows nothing, about TWRP's own app, which changes SYSTEM, or about not starting Android in between | the owner stuck, or 7 days lost | 115939d |
| Low | USERDATA mounted under another name was not noticed; no rights to the cable read as "not in TWRP" | confusing stops | f6b7644 |
| Low | Private keys, saved networks and traces of the building machine were not looked for. There was one: the private TLS key Debian makes for each computer, here the same for every phone and public | nothing in KiteOS uses it; a server somebody installs later might have | a9508ee, 2470add |

## Checked, and right

- **TWRP 3.6.2**: name, size and checksum as in the guide and on its maker's page. It says `jackpotlte` and `samsungexynos7885`, has its
  partitions where the scripts look, gives root over adb, and its busybox (1.22.1, 64 bit) has every command and option used, also past 4 GiB.
- **The backup** is compared byte for byte by checksum on both sides. Without a copy: Android's own large partitions, and the boot loader's
  hidden area of the chip, which nothing here writes.
- **Start-up image**: no KiteOS, no file system, damaged files, three failed starts and a power cut each end in a screen with a way on.
  Starts are counted until the login page is *started*: a login page that runs but shows nothing counts as good. Then TWRP is the way in.
- **No firmware found**: noted, told after signing in, and the start goes on after 10 seconds.
- **The image** holds no firmware, account, password, host key or machine-id. The development image is refused for passing on when a key is in it.
- `heimdall` 2.1 in Debian 13 and `samloader` know the commands in the guide (read in their own documents, not run).

## Proof so far

Image run 51657108797: 35 checks, all good, in QEMU, among them the VM killed in the middle of filling the partition (the next start finished it),
damaged files repaired after a press, the offer after three failed starts, and every Android partition the same byte for byte after all of
it; 33 checks of the scripts on a phone made of files. Kernel run 51657013606. The rescue shell over the USB cable has not been tried
anywhere: the VM has no such port.

## Open, with the risk

- **The rescue mode is a root shell for whoever holds the phone**: Volume up during a start is enough. Looked at again on 27 December 2026, with encryption in: the home is shut there, what it gives is still less than
  TWRP's, and it stays. What somebody can plant in the system, and what to do after the phone was in other hands: [ENCRYPTION.md](ENCRYPTION.md), "What it is worth".
- **Not known: whether TWRP starts on generation M**, whether the OEM switch erases, and what S-Boot says to our BOOT. The guide says so.
- No way into the rescue mode on purpose while the phone starts well enough to reach the login page.
- The scripts trust that TWRP reports the truth about the phone; a TWRP for this model on another model would pass.

## Not read

KiteOS's own packages (`kiteos/src`), the patches in `kite-os-patches`, the modem's package beyond its name, and uniLoader's source.
