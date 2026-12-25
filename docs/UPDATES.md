# Updates on the phone

What changes on a phone that is in use, how, and how to come back. **None of it has run on a phone, and no release exists.**
Written for the Galaxy A8 (2018), whose loader (S-Boot) starts one kernel from one place, the BOOT partition.

| What | Comes from | Installed by | When |
|---|---|---|---|
| Debian's security updates | Debian | apt, by itself | charging, on Wi-Fi |
| Debian's other updates, apps | Debian, Flathub, Brave | App Centre > Updates | when you say so |
| KiteOS's packages: shell, apps, compositor, the phone's own | releases of this repository | App Centre > Updates (`kite-update`) | when you say so |
| The kernel | one of those packages brings the file | Settings > Updates > Kernel (`kite-kernel`) | when you say so, after reading the way back |

Installing a package never writes a kernel to its place.

## If the phone does not start after a new kernel

Read this before the first one. Settings > Updates > Kernel says the same; a phone that does not start cannot show it.

1. **It starts anew again and again, or shows a KiteOS screen with a question.** Leave it alone. After three starts that got nowhere it says
   "The new kernel did not start KiteOS" and puts the former one back by itself after 30 seconds (Volume up: at once).
2. **Nothing on the screen, or it stands still.** Hold **Volume down + Power** for ten seconds. When the screen goes dark let go of Power only and
   **keep Volume down** until "former kernel" is on the screen. KiteOS then asks whether that one shall stay.
   *(Only when the release has a second kernel in it; the page in Settings says so.)* A blue warning screen instead is Samsung's
   Download mode: let go of everything, press Volume down once, and it starts again *(not verified)*. Nothing has changed then.
3. **That does not help either.** Start TWRP: Volume up + Power, from switched off (one that stands still: hold Volume down + Power for 8 seconds first, then at once these). **Install > Install Image**, folder `/data/boot`,
   `kiteos-former.img`, choose **Boot**, swipe. Then Reboot > System. No computer needed. TWRP opens in another folder: tap `..` until you see
   `data`. **Boot and nothing else**: "Recovery" would replace TWRP itself, "System Image" Samsung's Android.
4. **TWRP cannot open `/data`** (damaged; encrypting the owner's home does not matter here, `/boot` lies outside it): from a computer, with the folder of any KiteOS image and the phone in TWRP,
   `bash flash.sh kernel . ~/a8-backup-1` ([PREPARE-PHONE.md](PREPARE-PHONE.md), step 8). Files and settings stay.

Nothing of this touches RECOVERY (TWRP), EFS or your files. **Without TWRP in RECOVERY no kernel is written from the phone**: ways 3 and 4 need it.
KiteOS looks for it each time (`--without-twrp` in a terminal, for somebody with a computer and Samsung's firmware beside the phone).

If the battery ends during the one or two seconds of writing, BOOT holds half a kernel: neither 1 nor 2 can work then, but 3 does. That is
why 40 % are asked for, or a charger and 15 %.

## How the kernel is written

`/usr/sbin/kite-kernel` decides whether, `/usr/lib/kite/phone/boot-partition` writes. The second is the only program of KiteOS that writes to a
partition other than its own. The start-up image has the same file, to put the former kernel back.

**Before anything is written:** the package is for this phone and completely installed; size and checksum are right; the image itself says that it is one of
KiteOS for this phone (a line 64 bytes behind its beginning); its modules are installed, whole and unchanged; it is not older; the kernel in BOOT is the one
that runs, and byte for byte what KiteOS knows of it; no other new one is on trial; TWRP is in RECOVERY; the battery; not close to the heat at which the phone
switches itself off; room on the disk. Then BOOT is copied to
`/boot/kiteos-former.img`, 32 MiB, and the copy compared.

**Another target is impossible** because none can be named. All of this must agree: name BOOT (any other is refused, whatever the file with the name says), 33,554,432 bytes
(RECOVERY has 39,845,888), sharing no sector with another partition, the only one of that name, on the built-in disk that KiteOS is on, not mounted, at the number and first sector noted at the first good start, and
holding an image of KiteOS for this phone. Every other partition of that disk must be locked at that moment, or nothing is written.

**While:** the image is in memory, checked there; only BOOT is unlocked, and locked again before it is read back from the storage and compared. A write that failed is
repeated twice, then the former kernel is written; so it is when the program that writes was ended by somebody, after a look at what BOOT holds. Nobody can switch off or put the phone to sleep through the system meanwhile, udev waits, and closing Settings does not stop it.

**After:** the kernel is on trial until a start gets as far as the sign-in. Then it stays, and at the next update of KiteOS the modules of kernels that nothing starts any more go.

| In `/var/lib/kite/boot` | |
|---|---|
| `holds` | what BOOT holds |
| `former` | what `/boot/kiteos-former.img` is |
| `trial` | a new one that has not proved itself yet |
| `refused` | the one that did not start: not offered again |
| `place` | BOOT's number and first sector |

By hand: `kite-kernel` says how things are, `sudo kite-kernel check | install | back`.

### Two kernels in one partition
S-Boot looks at nothing but the partition, and uniLoader cannot write to the storage. So:

- **Room:** one kernel with its start-up image takes 19 MB of 33.5. The former one, packed (LZ4), takes 8.3 MB and its start-up image 1.9: together about 29.5 MB. It fits, with 4 MB to
  spare; when it no longer does, the build says so and a release can leave it out.
- **By a button: built.** uniLoader looks at the buttons (GPA1 at 0x11cb0064, from Samsung's 4.4 kernel) 20 times in a tenth of a second. Volume down held, and neither of the others:
  the second one. A register that reads as nothing starts the first. Without the button nothing is different.
- **After failed starts, by uniLoader itself: not built.** It would have to remember them. Memory over a restart is the only place, and whether this phone keeps it nobody knows yet (the kernel's
  last messages rest on the same hope). A wrong memory would start an old kernel for no reason. To be looked at when `/var/lib/kite/boot/logs` has shown that it works.
- What starts far enough to run the start-up image is covered by its count of failed starts, without a button.

## KiteOS's packages

`kite-update`, KiteOS's own, with this for a phone: releases that have packages for other phones only are passed over; arm64 and "all" only; with a new kernel file come its modules; it
looks whether there is room; what it has fetched stays in `/var/cache/kite-update/pending` until it is installed, so that a power cut can be mended without the internet (Settings > Troubleshoot >
Repair updates), and the next start does that by itself, before the sign-in (`kite-update-finish.service`); only one runs at a time; a wrong clock is named as the reason when no secure connection is possible. It simulates first and never removes a package, but modules of old kernels. `--previous` goes
back one update (not the kernel: `kite-kernel back`).

A phone takes only what has a higher version. Raise `PHONE_REVISION` in `kiteos/version.conf` for every release.

## A release

A tag `v<year>.<month>.<number>` of this repository, with

- the packages for all phones and those of one: `kite-device-<phone>`, `kite-boot-<phone>` (the boot image as a file), `kite-kernel-<phone>-<date>` (its modules, a package of its own for each
  kernel, so that two lie beside each other), and the modules of the kernel before;
- `second-<phone>.bin`: this kernel, packed, for the release after this one;
- `kite-packages.sha256`, whose first line names repository and tag, and `kite-packages.sha256.sig`.

1. On main: raise `PHONE_REVISION`, write `docs/release-notes/<version>.md`, let *Kernel* and then *Image* finish green.
2. *Actions > Release > Run workflow*, version, "Make a draft". It refuses another branch, a commit without a green Image run, a version that is not higher, and packages that have changed
   without a higher version. It ends in a **draft**, which only the owner sees. It never publishes.
3. The owner: `tools/release/sign.sh sign v2026.12.17`, then publishes the draft.

**The first release has to be the one the phone's image was made from**, or phones cannot go back to what they came with: make image and release from the same commit.

## What the checksums are worth, and signing

Today the list of checksums comes from the same place as the packages, over TLS. That guards against damage, a cut-off download, a bad network and a false GitHub. It does **not** guard against
somebody who gets into the GitHub account or changes a workflow: such a person changes the list, too, and every phone would install it as root.

A signature by a key that is **not** on GitHub closes that. It is built and tested, and off until there is a key:

1. `tools/release/sign.sh new-key` on the owner's computer. It asks for a passphrase and says where the key is. Make a second one for the drawer.
2. Put the public halves into `packages/kite-device-phone/usr/share/kite/keys/releases/` and commit them. From the first image or update that has them, a phone installs
   only what one of these keys has signed. The signature covers the tag: an old list is not good for a new release.
3. Sign each release as above. The script checks every file of the draft against the list first and shows what is in it.

What a signature does not do: prove that the files were built from the source (GitHub builds them, the owner signs what GitHub built), or tell a phone that somebody keeps new releases from it.
The first update on a phone whose image has no key still rests on TLS; an image made after step 2 does not. **Losing both keys** means that phones have to be told by hand.

## Tests

| | Shows |
|---|---|
| `tests/test-kernel-update.py` | `kite-kernel` and `boot-partition` on a loop device with real packages and locks: every refusal, a full disk, wrong places, writes that fail, a kill at each step; again with busybox |
| `tests/test-phone-update.sh` | `kite-update` with real dpkg and apt and a made-up GitHub: damaged, cut off, older, another phone's, unsigned, full disk, wrong clock, power cuts |
| `tests/release/test.sh` | versions beside the last release, signing |
| `tests/boot` | uniLoader's code on a PC with damaged data, and whole in QEMU with two real kernels |
| `tests/vm`, `kernel_update` | the whole system: the machine switched off while BOOT is written, three failed starts, volume down, a good start; EFS, RECOVERY and SYSTEM the same byte for byte |
