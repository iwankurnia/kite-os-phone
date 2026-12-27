# Updates on the phone

What changes on a phone that is in use, how, and how to come back. **None of it has run on a phone, and no release exists.**
Written for the Galaxy A8 (2018), whose loader (S-Boot) starts one kernel from one place, the BOOT partition.

| What | Comes from | Installed by | When |
|---|---|---|---|
| Debian's security updates | Debian | apt, by itself | charging, on Wi-Fi |
| Debian's other updates, apps | Debian, Flathub | App Centre > Updates | when you say so |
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
4. **TWRP cannot open `/data`** (damaged; encrypting the owner's home does not matter here, `/boot` lies outside it): from a computer, with the phone in TWRP and the folder of the KiteOS image it was made from, or of the release it had last (another's kernel starts, but its drivers are not on the phone: no Wi-Fi),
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

### A power cut while BOOT is written: no check in uniLoader (decided 27 December 2026)
uniLoader could sum up the first kernel at each start and take the second when it is damaged. It does not, and should not before this phone has started many times:

| | |
|---|---|
| What it would save | the way over TWRP (3, above), after a cut within the one to two seconds of writing. The battery is built in and has 40 % by then, so only a crash of the running kernel or ten seconds on the buttons can do it, once for each new kernel |
| What it costs | 17 MB read with caches off at **each** start: about half a second to a second and a half, an estimate from the 2.1 million steps of `second_sum()` at 0.3 to 0.7 µs each. Unpacking the second kernel is estimated the same way |
| What it risks | new code in the first program that runs, on every start, with no screen that says why. A wrong sum (a build that packs in another order, a bit in memory) would start the old kernel for no reason, and its modules may be gone |
| What it misses | uniLoader's own constants lie **behind** the kernels in the image (`linker.lds.S`: `.rodata` and `.data` come last). A cut leaves them old, or half: the program that is to check would itself be damaged in most cases |

**Better, later, and without anything that runs at a start:** the order of writing. With `.rodata` and `.data` before the kernels, and the second kernel at a fixed place (21 MiB, room for 11), `boot-partition` could write the
second kernel first, then the first MiB (uniLoader), then the rest. A cut during the first part leaves the old kernel whole; during the last, uniLoader and the second one are whole, and Volume down starts it. What stays is a window of about
20 ms in place of one to two seconds. It moves things in the image that S-Boot loads, so: after the first releases have started on the phone, with `tests/boot` for both halves.

## KiteOS's packages

`kite-update`, KiteOS's own, with this for a phone: releases that have packages for other phones only are passed over; arm64 and "all" only; with a new kernel file come its modules; it
looks whether there is room; what it has fetched stays in `/var/cache/kite-update/pending` until it is installed, so that a power cut can be mended without the internet (Settings > Troubleshoot >
Repair updates), and the next start does that by itself, before the sign-in, for Debian's updates too (`kite-update-finish.service`); only one runs at a time; a wrong clock is named as the reason when no secure connection is possible. It simulates first and never removes a package, but modules of old kernels. `--previous` goes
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
   without a higher version. It signs the list and ends in a **draft**, which only the owner sees. It never publishes.
3. The owner looks at it, `tools/release/sign.sh draft v2026.12.17`, and publishes the draft.

**The first release has to be the one the phone's image was made from**, or phones cannot go back to what they came with: make image and release from the same commit.

## Signing

Each release has a list of checksums, and the list is signed. A phone has the public half of the key from its first image on (`/usr/share/kite/keys/releases/2026-1.pem`)
and installs nothing of KiteOS that is not on a list signed with it. The first line of the list names the release: an old list is not good for a new one.
Debian's and Flathub's packages have signatures of their own and nothing to do with this.

**The key is in GitHub** (the owner's decision, 25 December 2026): secret `KITE_RELEASE_KEY` of the environment `release`, which GitHub gives to workflows on main only. GitHub shows
it to nobody, the owner included, and there is no other copy. One small job of the *Release* workflow has it, after the green Image run and after every file was compared with the list; no pull request
starts it, and it checks its own signature with the public half.

| This protects against | This does not |
|---|---|
| files that were damaged or exchanged on the way, by a network, a proxy or a mirror | **somebody who is in the GitHub account, or may push to main: they can have the workflow sign what they like, or take the key out and sign with it for ever**, and every phone installs it as root |
| somebody who can change the files of a release and nothing else | a fault or a trap in the source itself: GitHub builds and signs what is on main |
| an old release put up as a new one | somebody who keeps new releases from a phone: it is not told that there is one |

So the account is what matters: two-factor sign-in, few tokens, nobody else with the right to push. A key kept outside GitHub would close the first line on the right; it
can be brought in later in the same way as a second key.

**When the key is lost** (the secret deleted or overwritten, the environment or the repository gone) and there is no second one, no phone takes an update of KiteOS any more, and no
update can mend that. Somebody has to put a new public half on each phone by hand, as root, or write a new image. Debian's security updates go on. So:

**A second key, before the first goes. Do it soon after the first release.**
1. `tools/release/sign.sh new-key`: it makes a key and gives it straight to GitHub as `KITE_RELEASE_KEY_2`; it is on no disk. It never replaces one.
2. Commit the public half that it leaves in `packages/kite-device-phone/usr/share/kite/keys/releases/`, and raise `PHONE_REVISION`.
3. The next release is signed with both keys. Phones take it because of the first one, and know the second one from then on. Each later release has both signatures, so a phone
   that was in a drawer for a year finds its way, too.
   That helps when one secret is deleted or overwritten. Both are in the same place: against the loss of the repository or the account only a copy outside GitHub would.
4. Either key alone is enough from then on. Take the public half of a lost one away only when no phone is left that knows nothing else.

The workflow refuses to sign with a key whose public half is not committed, and with none that the last release's phones know.

## Tests

| | Shows |
|---|---|
| `tests/test-kernel-update.py` | `kite-kernel` and `boot-partition` on a loop device with real packages and locks: every refusal, a full disk, wrong places, writes that fail, a kill at each step; again with busybox |
| `tests/test-phone-update.sh` | `kite-update` with real dpkg and apt and a made-up GitHub: damaged, cut off, older, another phone's, unsigned, signed by somebody else, an old signed list for a newer release, full disk, wrong clock, power cuts |
| `tests/release/test.sh` | versions beside the last release; signing with one key, two, a wrong one; that only one job can reach the key |
| `tests/boot` | uniLoader's code on a PC with damaged data, and whole in QEMU with two real kernels |
| `tests/vm`, `kernel_update` | the whole system: the machine switched off while BOOT is written, three failed starts, volume down, a good start; EFS, RECOVERY and SYSTEM the same byte for byte |
