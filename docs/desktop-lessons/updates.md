# Updates: lessons for laptops

Read in kite-os 2026.12.16's `kite-update` and `kite-updates-count`. All of it is in `kiteos/src` here and passes KiteOS's own tests.

## 1. An update that is cut off can always be finished, also offline
- **What:** the packages lie in `/var/cache/kite-update/pending` until they are installed, and `--repair` goes on with them.
- **Evidence:** a test with a real dpkg (`tests/phone-update.py`, "cut between a kernel's file and its modules"): a power cut between two of KiteOS's own packages of which one
  needs the other leaves a state that neither `dpkg --configure -a` nor `apt-get -f install` can finish, because no apt source has the missing one. apt offers to remove instead, kite-update rightly refuses, and
  the laptop is stuck until somebody downloads a .deb by hand.
- **In kite-os today:** the files are in a temporary folder that a power cut empties; `kite-shell` needing a new `kite-wayfire-plugins` is such a pair.
- **Change:** kite-system, small (`pending()`, `go_on()`, a few lines in `recover()`).
- **How to check:** `dpkg --unpack` one of such a pair, then `kite-update --repair` without network.

## 2. Room is looked at before, not after
- **What:** the update adds up what the packages need and stops with a sentence when it is not there.
- **In kite-os today:** no look at the disk; a full one ends in a half installed system, or a Python traceback when the download does not fit. On the Chromebook's 32 GB that is not far-fetched.
- **Change:** kite-system, small.

## 3. Downloads on the disk and not in the memory
- `/tmp` is in memory on Debian 13. A release's packages take that much of the 4 GB away while apt works. Now `/var/tmp` and the cache.

## 4. A wrong clock is called a wrong clock
- After an empty battery a laptop can be in 1970 or 2036; every secure connection fails, and "certificate is not yet valid" helps nobody. kite-update says what the clock says.

## 5. Signed releases
- The same step as on the phone (`UPDATES.md`, where the key now is in GitHub: that closes less): today whoever gets into the GitHub account can install anything as root on every KiteOS machine. `tools/release/sign.sh` and some 40 lines in kite-update; needs a key that the owner
  keeps off GitHub. Of all of these the one worth most.

From the independent audit (`handover/audit-updates.md`), all in our copy of `kite-update`:
- **Two at once** (App Centre and a terminal): on laptops, too, nothing keeps them apart but dpkg's lock, which does not cover downloading and keeping. `only_one()`, a lock in /run.
- **An update that a power cut broke off is finished at the next start**, before the sign-in: `--finish`, `the_rest()` and `kite-update-finish.service`. A shell of which half is new may not come up, and "Repair updates" is in it. It needs `pending`, which laptops do not have yet.
- A download that breaks off is tried again twice before all of it is thrown away.
- A workflow that takes what another one built from GitHub's cache fails when the account has more than 10 GB in it: build it when it is missing.
