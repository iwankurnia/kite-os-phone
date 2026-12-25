# Hand-over: independent audit of updates on the phone

Branch `wip/audit-updates`, 25 December 2026, cut from `wip/updates` (a8ed0881). The auditor wrote none of what was audited. **Nothing has run on a phone.**
How it works: [../UPDATES.md](../UPDATES.md); what the track itself says: [updates.md](updates.md).

## Found and mended
| | Fault | Consequence | Test |
|---|---|---|---|
| High | `exchange()` took a writer that had been killed (SIGKILL, no memory) for one that had refused: "nothing was written", and the record of the trial was thrown away | half a kernel in BOOT, "ready" in Settings, and a phone that starts TWRP only after the next restart, with nobody told | `test-kernel-update.py`, "only the writer is killed" |
| High | the same in the start-up image, `put_back()` | goes on, and restarts later into half a kernel | `test-put-back.sh` |
| Medium | A power cut while KiteOS's packages are unpacked: only "Repair updates" in Settings finishes it, and Settings needs the shell that is half new | a phone without a desktop, and no way for its owner | `phone-update.py --finish`, `phonevm.py` (`kite-update-finish.service`) |
| Medium | (second round, over the mending above) cut between two packages dpkg finds nothing wrong, and `--finish` threw the rest away | half of KiteOS new, the other half not | `phone-update.py`, "cut between two packages" |
| Medium | Two `kite-update` at once (App Centre, terminal): the second one deletes what the first is installing from | an installation that breaks in the middle | `phone-update.py`, "two at once" |
| Medium | "Do not write without TWRP" stood in a document only | no way back but Samsung's firmware, which erases everything | `test-kernel-update.py`; the real images of TWRP 3.6.2, 3.7.0 and Samsung's recovery are told apart |
| Medium | `sign.sh` showed and checked fewer lines than a phone reads: sha256sum skips a line it does not understand | a list with a hidden line, signed by the owner | `tests/release/test.sh` |
| Low | kite-kernel ran in the control group of the app that asked | ended with the session, or paused with the app, in the middle of writing | read, `CGROUP` |
| Low | After kite-kernel alone was killed, the next one could look at BOOT before the writer had begun | a new kernel without a trial, so no way back by itself | `test-kernel-update.py` |
| Low | Any app could hold the writer's lock (readable file in /run) | no kernel written, above all not the former one | `umask 077` |
| Low | A storage that reports an error on "keep it" counted as good once it could be read back | a kernel that is gone after a power cut | "the storage never says" |
| Low | A full disk between the failed and the rescuing write; notes cut off; two partitions that share sectors; heat near the limit; "former kernel" on the screen for one that is not; leftovers of an update put over other packages later; one break of the network lost the whole download | see the tests | each has one |

| Low | Any app may open a file as a disk (udisks); one with a partition BOOT in it counted as a second one | "two partitions called BOOT": no kernel written, nor the former one put back. Never a write elsewhere | `phonevm.py`, forged.img |
| Low | An Image run of one part of the tests, or of the development image, made a commit fit for a release | a release without the whole test | `run-name` in image.yml |

Nothing critical was found: no way to make `boot-partition` write to another partition of the phone.

## Tried in order to write elsewhere than BOOT
| Tried | What stops it |
|---|---|
| Another name in boot.conf; BOOT with RECOVERY's size; a smaller one; another number or first sector than noted; two of that name | refused, `test-kernel-update.py` |
| A table in which BOOT and RECOVERY share sectors | refused now, new test |
| A card, a stick, a file opened as a disk | passed over: type SD, USB, virtual |
| The device's node pointing elsewhere | number in /dev and /sys compared; after unlocking, the lock of the partition found in /sys is looked at |
| An image larger than BOOT | refused; the kernel ends a write at the partition's end |
| Two writers, a killed writer whose dd goes on | one lock, held by the last of them; waited for |
| Forged notes | /var/lib/kite/boot is root's; what they name is compared with the file and with BOOT |

What it cannot stop: root writing to the whole disk by itself.

## Signing, built here on the owner's word (25 December 2026)
The key is GitHub's (environment `release`, main only), its public half is in `kite-device-phone`. `release.yml`: files > sign (or trial, with a throw-away key) > draft. `sign.sh`: `draft` and
`new-key` for the owner, `check`, `sign`, `verify` for the workflow. A signature file may hold several signatures, for a change of keys. The way to sign on the owner's computer is gone.
**The real key has not signed anything yet**: that job runs on main only, with "Make a draft".

## State, 25 December 2026, 23:20, finished
| Run | Commit | Shows |
|---|---|---|
| Updates 51804081360 | 272fc796 | green: `kite-kernel` and `boot-partition` with Debian's tools and with busybox, `kite-update`, signing |
| Kernel 51787528228 | 394fbab1 | green; its source has not changed since |
| Image 51805138423 | 272fc796 | **red, 89 good and 3 not**, all three the shell's: the lock screen opens with the PIN, "and takes the PIN" (both red on main, too, 51788932069), and "a tap into its search opens the keyboard" (good on main and on the laptop; not looked into). Everything about updates and BOOT is good; EFS, RECOVERY and SYSTEM the same byte for byte |
| Release 51812351500 | d30398d5 | green, the trial: packages built there because GitHub's cache had lost them (51811767058 stopped at that), the files twice and the same, signed with a throw-away key, which phones refuse |
| Laptop, `tools/local round` | 394fbab1 | good but for two checks that unchanged main fails in the same way: "pulled down in one jump it goes too", and "the Wi-Fi password's field stands clear of the keyboard" |

After 272fc796 only documents, main's HANDOFF and `release.yml` have changed. That one starts by itself on `wip/updates*` only again.

## Left, and why
- **The real key has not signed anything yet.** The job `sign` runs on main only, with "Make a draft": the first release tries it. `trial` does the same with another key.
- One key, one place: a second one soon after the first release ([../UPDATES.md](../UPDATES.md), "Signing").
- The battery that ends in the one or two seconds of writing: BOOT is half a kernel then, and TWRP the way back. uniLoader could compare a checksum and start the second kernel; not built.
- An update of Debian's that is cut off exactly between two calls of dpkg leaves packages that are not set up, and no note of dpkg's: "Repair updates" finishes it, the next start does not.
- `--previous` cut off by a power cut is finished as far as dpkg can; the rest wants another `--previous`.
- Root can write to the whole disk by itself.
- Not tried with a real fault of a chip: the storage that refuses is a full disk behind a loop device, no dm-flakey.

## Only the phone can tell
What [updates.md](updates.md) lists, and: that TWRP 3.6.2 in RECOVERY is recognised there (it is in its published file; 3.7.0 too, Samsung's own is not taken for it); that the names in
the storage's table are those of the fstabs, BOOT among them; the critical temperatures its sensors report; how long a start takes that finishes an update.
