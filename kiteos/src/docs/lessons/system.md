# Lessons of the phone, area "system" (updates, power, start, firewall)

One line a lesson: done / was there / left out and why. "Costs" is what it takes on battery.

## Updates (updates.md)
- **1, finished also offline: done.** What is being installed (an update, going back, an extra, a repair) lies in `/var/cache/kite-update/pending`
  until it is set up; `recover()` goes on with it, and `kite-update-finish.service` does that before the sign-in when a power cut left something
  (`kite-update --finish`). `tests/test-update.sh`: the real program, dpkg and apt with made-up packages, killed at many moments, finished
  without a network each time. Found on the way, and mended: after some cuts only dpkg's own notes (`/var/lib/dpkg/updates`) say so, `dpkg --audit`
  is silent and apt refuses everything; "Repair updates" then said all was well. And a package that needed something new of Debian's was given up before
  `apt-get -f install` was asked. A computer coming from 2026.12.19 has all this from the update after that one. Costs nothing: two conditions looked at once per start.
- **2, room looked at before: done.** What the packages hold, two copies, what apt says Debian's part takes, and 100 MB to spare; else one sentence and nothing is changed.
- **3, downloads on the disk: done.** `/var/tmp` and the cache; `/tmp` is memory.
- **4, a wrong clock is called one: done**, in kite-update and App Centre.
- **5, signed releases: built, off.** No public key in the package, so nothing changes. `scripts/sign-release.sh`, `docs/SIGNED-RELEASES.md`; tried with throw-away keys.
- **Two at once: done**, a lock in /run. **A download that breaks off is tried again twice: done.**
- GitHub's cache in a workflow: was no matter here, no workflow of kite-os uses it.
- In a virtual machine with the packages of 2026.12.19 installed (the whole system, GRUB, greetd): its own kite-update brought the new
  packages and what they need of Debian's; the machine switched off at some twenty moments of the update after that, without a network
  at the next start: finished each time before the login page, `dpkg --verify` clean, some 30 s longer at worst. The start-up picture stays meanwhile and says "KiteOS is finishing
  an update. Please leave the computer on." (pictures taken; before, a text console with "login:" stood there). Nothing of the start but the sign-in waits for it, so a maintainer script that
  restarts a service cannot lock it up; ten minutes are the limit. `--previous` in the VM: the packages and the boot line as they were.
  What was unpacked in the update *from* 2026.12.19 itself cannot be helped: the old kite-update keeps nothing.
- `tests/update/released.sh`: 2026.12.19 to this checkout and back, in a container, with the kite-update out there. Good, both ways.

- The switched-off machine found what the tests with made-up packages had not: `apt-get install --assume-no`, which looked how much room is needed, installs when apt has nothing to ask.
  Asked with `--print-uris` now, and the tests have the case.

## Power (power.md). No saving was measured: only a laptop can show one.
- **1 and 3, rcu_nocbs=all and workqueue.power_efficient=1: done**, `/etc/default/grub.d/kite-idle.cfg`, with the way back in it (recovery mode starts
  without them; `KITE_FEWER_WAKEUPS=no`). An installed computer gets them once, by the postinst; going back takes them out. In the VM: "Offload RCU
  callbacks from CPUs: 0-1", `power_efficient` says Y, starts. Not tried: the Chromebook, an encrypted disk (the line is the same there; nothing in it concerns the disk).
- **2, what woke the laptop: done** (`kite-power sleep`, Settings > Battery). Tested with made-up counters; whether each firmware counts its lid only a laptop can say. A switch per device: left out, the lesson's "later".
- **4, no lockup detector on battery: done**, in Battery saver and Balanced. Costs the log line when a processor hangs for 20 s.

## Sound (audio.md)
- **1, kite-resource-report shows wake-ups: done**, the ten busiest devices a second.
- **2, speakers whose amplifier has no firmware: done** for the HDA drivers of CS35L41, CS35L56 and TAS2781, by their own words in Linux 6.12. No laptop with one was here: what
  the drivers say was read, not heard. SoundWire amplifiers (the newest laptops) are not looked at. Costs one look a start, only on such computers.

## Start (image.md)
- **3, a start-up image with this computer's drivers only: built, off** (`sudo kite-small-start on`). Debian's image and entries stay as they are.
  In a VM with GRUB: 20 MB in place of 53, 30 drivers in place of 875; made after the first start, taken from the second; a broken small image: the next start took the large one by itself and
  the small one was not made again; gone when the large one is made anew; "off" leaves nothing. No time was won in the VM (its loader reads from memory); a laptop's 7 s of loader has to show it. An encrypted disk is refused (GRUB cannot
  note a failed start there), so it cannot fail one.
- **4, the login and the Firewall: done.** The nmcli went in 1.0.2; Python has gone from the start, and the kernel's parts of nftables, which were most of it, load beside the rest.
  In a VM on a busy computer kite-firewall.service took 3.3, 2.0 and 1.6 s in 2026.12.19, 1.5, 1.9 and 1.7 s without Python, and 0.2, 0.8 and 0.9 s with the modules; the login was there
  after 5.7 s on average before and 5.1 s after. On a laptop: `systemd-analyze critical-chain graphical.target`.

## Apps and the system (system.md)
- **1, an installation outlives App Centre: was there** (`keep_going` in kite-storage and kite-update).
- **4, apps that may not use a metered network: done**, a page in the Firewall. Tried with a real kernel, control groups and connections (`tests/firewall/metered-network.sh`), the page in the desk; a real hotspot not.
  An app that is started in a terminal, and web apps apart from their browser, cannot be told; what an app sends in the first second of a network has gone. Costs nothing without such an app, else a wake-up when an app starts.
- **5, "Check for updates" asks Debian: was there** (`kite-storage refresh`). **8, 9, 10** (the Firewall's lock, a line end in a network's name, "Clear" after a restart): **were there**, in kite-firewall 1.0.2.
- **11, a .deb exchanged between question and installation: was there** (`--expect-sha256`). **15, nosuid on the disk for apps: was there**, with the migration.

## In the background (background.md)
- **1, OOMPolicy=continue: was there** (`appscope`, `kite-run-app`).
- **4, first step, who is ended first: done** (`kiteshell/memorder.py`, kite-powerd). The kernel says when programs wait for memory; nothing runs until then. earlyoom no longer prefers Brave and the
  office by name. Tested with made-up windows and /proc, the kernel's trigger opened as an ordinary user; a computer that really runs out was not tried.

## Browser (browser.md), modem (modem.md)
- **1, Memory Saver at its most eager on 4 GB or less: done**, a policy in /run. That Brave takes it: `brave://policy` on such a laptop.
- **3, `file`, so that xdg-open finds the app: done**, a dependency of kite-shell. In a container: a PDF was "unknown" and is `application/pdf`, for Preview.
- **modem 2, ModemManager where there is a modem: done**, with kite-system, started by udev. In the VM it is disabled and does not run. A real modem was not here.
  Modems that are only a serial port, and built-in ones their maker has locked (FCC unlock), need a hand: docs/USING.md.

## Left out
- A switch for each device that may wake the laptop, SoundWire amplifiers, the kernel's pressure report in place of earlyoom, a page in Settings for kite-small-start: larger than what was asked, or
  a taste of the owner's. `usb-modeswitch` for old USB modems that first show a CD: `sudo apt install usb-modeswitch`.
- Not tried anywhere: an encrypted disk and the Chromebook with the new boot line; a computer that runs out of memory; a signature by a real key; a laptop with a modem, with such an amplifier, on a metered network.

## New Debian packages
kite-system: modemmanager (with libmbim, libqmi, libqrtr), mobile-broadband-provider-info. kite-shell: file (libmagic). 2.7 MB to fetch, 22 MB on the disk of a bare system. They are Depends, which the kite-update of 2026.12.19 brings (tried).
No new kite-* package.
