# From the image track

Sizes and times: one KiteOS laptop with an NVMe disk, 24 December 2026, read with `systemd-analyze`, `lsinitramfs`
and `gh api`; nothing was changed on it. kite-os read at v2026.12.16.

## 1. The buttons of the login and lock screens lie half under the on-screen keyboard

- **What:** on a computer with a touch screen and no keyboard, the row with Accessibility, Power and Keyboard at the
  bottom of the login, lock and first-start pages can be covered by the keys. Tapping Power then types a letter.
- **Evidence:** seen in screenshots of the VM at scale 2.5, before and after the change. Expected on any tablet whose
  scale is not 1, since the scale is set after the page has opened; not looked at on one.
- **In kite-os today:** `kitelock/ui.py` (`add_keyboard`) and `kitesetup/view.py` (`on_size`) size the keys again when
  the page's size changes, but place the row only once, by the first height.
- **Change:** kite-shell, small: `kite-os-patches/0007`, about 20 lines. Little can go wrong.
- **Check:** a tablet at 150 % without its keyboard: login page, then lock it.

## 2. Build artifacts are kept for 90 days: 77 GB so far

- **What:** every run of *Build ISO* leaves its ISO, packages and VM pictures on GitHub for 90 days, though the release
  has the same files. The account's artifact storage is full, and uploads of the other repositories failed on
  24 December ("Artifact storage quota has been hit").
- **Evidence:** measured. 525 artifacts, 77.4 GB in kite-os; one ISO is 2.37 GB; `expires_at` is three months ahead.
- **In kite-os today:** `upload-artifact` in `.github/workflows/build-iso.yml`, `vm-test.yml` and
  `build-compositor.yml` has no `retention-days`.
- **Change:** `retention-days: 2` for the ISO and the packages (the VM test of the same run needs them for an hour),
  14 for the VM pictures. No package. Small: four lines. A run tested again after two days has to build again.
  Deleting what is there now is the owner's decision.
- **Check:** `gh api repos/iwankurnia/kite-os/actions/artifacts` after the next build shows the nearer date.

## 3. The start-up image carries every computer's drivers: 75 MB

- **What:** an installed laptop loads 75 MB at each start: AMD, NVIDIA and server network drivers beside its own.
  With only its own (`MODULES=dep`) starting is quicker, and so is every update that makes the image again.
- **Evidence:** the size is measured (243 modules; amdgpu, nouveau, mellanox on an Intel laptop), as is the boot
  loader's 7.3 s, of which `GRUB_TIMEOUT` is 1 s. How much of the rest is this file is **not** measured. The phone's
  image, with only a file system check and a rescue shell in it, has 1.9 MB.
- **In kite-os today:** Debian's default `MODULES=most`; kite-system only adds `i915`
  (`usr/share/initramfs-tools/modules.d/kite.conf`), and `kite-drivers` trims firmware packages, not this.
- **Change:** kite-system, medium: `dep` for the newest kernel once a start has succeeded, and a second image with
  `most` behind the menu that appears after a failed start (`01_kite_failed_boot` is there already). What can go
  wrong: a disk moved to another computer needs that second entry; encrypted disks and the splash must be tried.
- **Check:** by hand on one laptop: a copy of the configuration folder with `MODULES=dep`,
  `mkinitramfs -d <copy> -o /boot/initrd-test`, chosen once in GRUB; compare `systemd-analyze` and the size.

## 4. With the Firewall installed, the login waits 0.6 s for a question nobody can answer yet

- **What:** at start-up kite-firewall asks NetworkManager which networks are in use, before NetworkManager runs. The
  login screen waits for it: greetd, after the user sessions, after the network, after the firewall.
- **Evidence:** measured: `kite-firewall.service` 585 ms, the largest step in `systemd-analyze critical-chain
  graphical.target` (login at 3.09 s). That `nmcli` and Python are most of it is read from the source, not measured.
- **In kite-os today:** `kite-firewall-helper apply` calls `network.active()` (`nmcli`), builds the rules and runs
  `nft`; `kite-firewall.service` runs it before `network-pre.target`. The dispatcher script `90-kite-firewall` runs it
  again when a network comes up, so the answer at start-up is not needed.
- **Change:** kite-firewall, small: `apply` also saves the rules for "no network yet" to a file, and the unit loads
  that file with `nft -f`. What can go wrong: an old file after a change of settings, so `apply` must always write it,
  and a missing file must fall back to `apply`.
- **Check:** `systemd-analyze critical-chain` before and after; `sudo nft list table inet kite_firewall` the same.

## Also

`kite-os-patches/0002` mends a fault that would move shared libraries on any processor but amd64, and `0001` keeps
`kite-update` to its own processor's packages: harmless on laptops, needed before KiteOS is built for ARM.
