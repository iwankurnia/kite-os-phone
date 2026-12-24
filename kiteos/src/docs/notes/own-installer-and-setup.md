# KiteOS's own installer and first-start setup (plan)

Status: **plan, not built.** Agreed with the owner 2026-12-21. Replaces Calamares.

## The idea

- The USB stick's boot menu offers **Try KiteOS** and **Install KiteOS**.
- The installer only puts KiteOS on the disk: where it goes, whether it is
  encrypted, then the copy. No language, keyboard or account pages.
- On the first start of the installed computer, a full-screen **setup**
  (like Windows' out-of-box setup) asks for region, network, updates,
  account, sign-in and extras, then opens the desktop.
- Side effect: KiteOS can be installed on a computer for someone else, who
  makes their own account at the first start.

## Decisions (owner, 2026-12-21)

| Question | Decision |
|---|---|
| What does the installing | **Own installer**: KiteOS-styled front end + own back end reusing the KiteOS installer scripts. Calamares and Qt 6/QML leave the ISO. |
| Disk choices | **Full set**: erase disk, install alongside (shrink Windows or Linux), choose a partition. Encryption on/off + passphrase stays in the installer. |
| Moves to the first start | **All four**: region (language, keyboard, time zone), network + updates, account + sign-in, extras. |
| How the setup runs | **Before login**, full screen in place of the login screen; makes the account at the end and opens the desktop; switches itself off. |

## Today (what is replaced)

- Boot menu: one "Try or install KiteOS" entry + Utilities
  (`live/config/bootloaders/grub-pc/grub.cfg`, renamed by hook
  `0950-kite-boot-menu.hook.binary`); `--debian-installer none`.
- `kite-install` starts Calamares from the live desktop
  (`live/config/includes.chroot/usr/bin/kite-install`).
- Calamares sequence (`etc/calamares/settings.conf`): ~30 steps. KiteOS's own:
  `kite-login`, `kite-hibernate`, `kite-bios`, `kite-encryption`,
  `kite-drivers`, `kite-signin`, `kite-finish`
  (`usr/lib/kite/installer/*`, `kite-hibernate-setup`, `kite-drivers`,
  `kite-face`). Calamares' own: partition, mount, unpackfs,
  luksbootkeyfile, sources-media, machineid, fstab, locale, keyboard,
  localecfg, users, networkcfg, hwclock, services-systemd,
  bootloader-config, grubcfg, bootloader, packages (removes the live
  packages), plymouthcfg, initramfscfg, initramfs, sources-final, umount.
- Known traps already solved there, which the new back end must keep:
  `luksbootkeyfile` before `fstab` (crypttab key), `grubcfg` stripping
  `resume=`, LUKS1 with /boot inside, the EFI pointer and removable-media
  fallback (`finish-install`), the offline BIOS GRUB (`bios-grub`),
  cryptsetup kept only when encrypted (`disk-encryption`), ext4 only, swap
  file not partition.

## 1. Boot menu

- GRUB (UEFI and BIOS share `grub.cfg`): **Try KiteOS** (default, 5 s),
  **Install KiteOS**, **Try KiteOS (safe graphics)**, Utilities…
- Install KiteOS boots the same kernel and image with `kite.install` on the
  command line: the ISO does not grow.
- The live desktop keeps its "Install KiteOS" taskbar button; it opens the
  same installer in a window.

## 2. Install mode on the live system

- With `kite.install`, the live system's greetd `[initial_session]` starts
  `kite-installer-session` (cage, full screen, the installer as root) in place
  of the live desktop; the live account is still made, so the first page's
  **Try KiteOS instead** switches to the desktop.
- Closing the installer before it starts writing offers Restart / Power off /
  Try KiteOS.

## 3. The installer (`kite-installer`, new package, live only)

Python + GTK 3 with kiteui, like the other KiteOS apps; Mica title bar, the
wallpaper's accent. Removed from the installed system like Calamares was.

Pages:
1. **Welcome**: installer language (only for these pages), keyboard layout
   for the passphrase, Try KiteOS instead.
2. **Where**: the disks (name, size, what is on them). Choices, as they apply:
   - *Erase this disk and install KiteOS* (default on an empty or single disk);
   - *Install alongside Windows / <Linux>*: a slider shares the space; refused
     with a plain reason when BitLocker is on, Windows was hibernated or Fast
     Startup left NTFS dirty, or the partition cannot shrink enough;
   - *Choose a partition*: pick an existing partition to format for KiteOS
     (ext4), the existing EFI partition is reused.
3. **Encrypt** (toggle, off by default): passphrase twice, strength hint,
   the layout from page 1 shown next to it.
4. **Ready**: one plain sentence of what will happen ("Everything on
   *Samsung SSD 512 GB* will be erased"), Install.
5. **Installing**: progress bar + the current step in words; a log
   (`/var/log/kite-installer.log`, copied into the installed system).
6. **Done**: Restart (remove the USB stick when the screen goes dark).

Back end `kite-install-run` (shell, one function per step, plan written as
JSON by the front end, progress lines on stdout, `--dry-run` prints the
commands). Steps:

| # | Step | How | Replaces |
|---|---|---|---|
| 1 | Partition | sfdisk/parted; GPT + 300 MiB ESP on UEFI; MBR on BIOS; ext4 root; LUKS1 with /boot inside when encrypted; ntfsresize / resize2fs + parted for alongside | partition |
| 2 | Mount | target under `/target` | mount |
| 3 | Copy | unsquashfs `filesystem.squashfs` (or rsync from the live root) | unpackfs |
| 4 | Encryption key | `/crypto_keyfile.bin` added to the LUKS slot, before fstab | luksbootkeyfile |
| 5 | fstab + crypttab | UUIDs; ESP options as today's `fstab.conf` | fstab |
| 6 | Identity | new machine-id; placeholder hostname `kiteos`; locale `C.UTF-8` and the installer's keyboard until setup | machineid, localecfg, keyboard |
| 7 | Apt sources | offline media first, final sources after | sources-media, sources-final |
| 8 | Hibernation | `kite-hibernate-setup --apply --no-update` | kite-hibernate |
| 9 | Boot loader | `bios-grub`, grub-install with shim (Secure Boot), `resume=` kept, EFI pointer + fallback | kite-bios, grubcfg, bootloader |
| 10 | Live leftovers | remove live-boot, live-config, user-setup, squashfs-tools, the installer; `disk-encryption` decides cryptsetup | packages, kite-encryption |
| 11 | Drivers + sign-in | `kite-drivers trim`, `kite-face trim/install` | kite-drivers, kite-signin |
| 12 | Start-up image | plymouth theme, `update-initramfs -u -k all` | plymouthcfg, initramfs |
| 13 | Finish | `finish-install`, then mark **setup pending** (section 4) | kite-finish, kite-login |
| 14 | Unmount | sync, close LUKS | umount |

`users`, `locale`, `hwclock`, `networkcfg` move to the first-start setup.

## 4. First-start setup (`kite-setup`, in a kite-* package)

Shipped in a kite-* package (new `kite-setup`, on the ISO and kept installed)
so fixes follow the kite-update rule.

How it runs:
- The installer leaves `/var/lib/kite/setup-pending` and a greetd.toml whose
  `[default_session]` is `kite-setup-cage` (cage, full screen, as system user
  `_kitesetup`, the keyboard of `/etc/default/keyboard`), the same pattern as
  `kite-greeter-cage`.
- Changes that need root go through `kite-setup-apply` (root helper, run
  through a sudo rule for `_kitesetup` that exists only while setup is
  pending; input checked: user and host names, locale and zone names from
  the system lists).
- At the end: account made, KiteOS's normal greetd file back, pending flag
  and sudo rule removed, then the setup app signs the new account in through
  greetd with the password just chosen (as the login screen does), so the
  login keyring is made with it: the desktop opens. Battery: runs once, nothing left
  running.

Pages (Windows order, with Skip where Windows allows it):
1. **Region**: language, region formats, time zone (search + list, default
   from the chosen country). → `localectl`, `/etc/default/locale`,
   `timedatectl set-timezone`, locales generated if missing.
2. **Keyboard**: layout + a test field, optional second layout.
   → `/etc/default/keyboard`, `localectl`.
3. **Network**: Wi-Fi list (NetworkManager), password, hidden network;
   Skip. Time then set by NTP.
4. **Updates** (only when online): `kite-update --check`; installs what it
   finds, with progress; Skip.
5. **Account**: your name, login name (made from it, editable), password
   twice + hint, picture (KiteOS set or camera), computer name (made from the
   name, editable). → `useradd` with KiteOS's groups (today's `users.conf`),
   `chpasswd`, `hostnamectl`, AccountsService picture.
6. **Sign-in** (only when the hardware is there): face (kite-face, the IR
   camera) and/or fingerprint (fprintd), enrolled now or later; the same
   choice of where to use them as Settings > Sign-in.
7. **Extras**: Phone, Firewall, Notes, Wi-Fi channels (only on Intel Wi-Fi),
   ticked where they suit the hardware; installed with `kite-update --add`
   when online, otherwise listed as "add later in App Centre".
8. **Getting ready**: applies everything, then the desktop.

Reset: `sudo kite-setup --reset` ("prepare for a new owner": removes the
accounts and shows the setup at the next start); a Settings button for it is
a later step.

## 5. What leaves the ISO

`calamares`, `calamares-settings-debian`, `qml6-module-qtquick(-window)`,
`qt6-wayland`, `qt6-gtk-platformtheme` (kite-live list), `etc/calamares/**`,
the old `kite-install` wrapper; `install-flow.sh` and the CI VM test rewritten
for the new installer. Size saved: measured at build time and stated in the
hand-off.

## 6. Tests

- Unit: the partition planner (erase / alongside / partition, UEFI and BIOS,
  encrypted) against loop-device disks; `kite-setup-apply` input checks;
  greetd.toml switching; `kite-install-run --dry-run` command lists.
- VM (kitevm.py, QEMU): UEFI erase; UEFI encrypted; BIOS erase; Secure Boot
  (OVMF secboot); alongside an NTFS + an ext4 system made in the test;
  choose a partition; then the full first-start setup with and without
  network; hibernate and resume after both. CI VM test drives the new flow.
- Real hardware: decided with the owner before release (the Chromebook is
  the daily machine and is not reinstalled for this).

## 7. Order of work

0. **Mock-ups** of every installer and setup page with the real kiteui
   (headless render), for the owner's pick before any code.
1. Boot menu + install mode + back end with *erase* and *encrypt*; VM:
   UEFI, BIOS, encrypted, Secure Boot.
2. First-start setup (all eight pages); VM with and without network.
3. *Alongside* and *choose a partition*; VM with NTFS and ext4.
4. Calamares out, docs (`INSTALL.md`, `USING.md`, HANDOFF), CI, release.

## 8. Build contract (the three parts and how they meet)

Decided 2026-12-21 while building; changes to it are made here first.

### Changes to sections 2–4, decided while building
- **Install mode** is simpler than section 2: `kite.install` on the kernel
  line makes the live session open the installer full screen over the live
  desktop (`/etc/xdg/autostart/kite-install-auto.desktop` →
  `kite-install --fullscreen --auto`, which does nothing without
  `kite.install`). "Try KiteOS instead" closes it and the desktop is there.
  No second session type.
- The password hint is dropped from the Account page (the login screen has no
  place to show it).
- Dual boot: `os-prober` is added to the image; the back end turns it on
  (`GRUB_DISABLE_OS_PROBER=false`, menu shown 5 s) only when another system
  was found on the computer. Without another system GRUB stays as today.
- After setup the desktop opens through greetd's own protocol: setup runs as
  greetd's greeter, so at the end of "Getting things ready" it logs the new
  account in itself (create_session, the password just typed, start_session
  with the session kite-greeter starts) and exits, as the login screen does.
  PAM sees the password, so the login keyring is made with it (a one-time
  passwordless `[initial_session]` was dropped: the keyring would have had
  no password). `finish` writes what a normal install has (no
  `/etc/kite/greetd.toml`, the drop-in naming the packaged file) and does
  not restart greetd. The sign-in places chosen on the Sign-in page are
  switched on only after greetd has checked the password. The password is
  kept in memory only: after a restart past the Account page, or if greetd
  refuses, setup finishes and exits and greetd's next greeter
  (kite-setup-cage, which starts the login screen once nothing is pending)
  asks for it. `kite-setup-cleanup.service` is now only for
  `sudo kite-setup --reset` (removing the accounts at the next start).

### Part A: back end (`live/config/includes.chroot/usr/lib/kite/installer/`)
Python 3 package `kiteinstall/` + CLI `kite-install-run` (root):
- `kite-install-run probe` → one JSON object on stdout:
  `{"firmware": "uefi"|"bios", "secure_boot": bool, "ram": bytes,
  "min_size": bytes, "disks": [{"path", "model", "size", "transport",
  "removable", "live_medium": bool, "table": "gpt"|"dos"|null,
  "partitions": [{"path", "number", "start", "size", "fstype", "label",
  "esp": bool, "os": str|null, "used": bytes|null}],
  "free": [{"start", "size"}],
  "alongside": [{"partition", "os", "kite_min", "kite_max", "blocker":
  null|"bitlocker"|"hibernated"|"dirty"|"too-full"|"unsupported"}],
  "targets": [{"kind": "partition"|"free", "path"|"start", "size", "fstype",
  "os", "blocker": null|str}]}]}` (sizes in bytes; the live medium is
  listed but marked; `min_size` = smallest KiteOS, 20 GiB).
- `kite-install-run run PLAN.json [--dry-run]`. PLAN:
  `{"mode": "erase"|"alongside"|"partition", "disk": "/dev/…",
  "shrink": {"partition": "/dev/…", "kite_size": bytes} (alongside),
  "target": {"partition": "/dev/…"} | {"free_start": bytes, "size": bytes}
  (partition), "encrypt": bool, "language": "en_GB.UTF-8",
  "keyboard": {"model", "layout", "variant", "options"}}`. With
  `"encrypt": true` the passphrase is the first line of stdin (never in a
  file or on a command line). `--dry-run` prints the commands, runs nothing.
- Output while running, one line each, flushed: `STEP <id> <words>`,
  `PROGRESS <0.000-1.000>`, `LOG <text>`, at the end `DONE` or
  `FAILED <id> <message>`; exit status 0 / 1. Everything also goes to
  `/var/log/kite-installer.log`, copied to the new system's `/var/log/`.
- Step ids (section 3 table): `partition`, `format`, `mount`, `copy`,
  `keyfile`, `fstab`, `identity`, `sources`, `hibernate`, `bootloader`,
  `cleanup`, `drivers`, `signin`, `initramfs`, `finish`, `setup`, `unmount`.
  `setup` runs `chroot /target /usr/lib/kite/setup/kite-setup-apply prepare`
  (part C); the KiteOS scripts beside it (`bios-grub`, `disk-encryption`,
  `finish-install`, `kite-hibernate-setup`, `kite-drivers`, `kite-face`) are
  reused as Calamares called them. `login-setup` is no longer called (part C
  writes greetd's file).
- Must leave the installed system exactly as the Calamares install did for
  every check in `tests/vm/ci-vm-test.sh` after "installed system" (fstab
  options noatime / umask=0077, crypttab line, key file in the start-up
  image, GRUB pointer + fallback, BIOS GRUB offline, live packages gone,
  cryptsetup kept only when encrypted, plymouth theme, resume=).

Additions made while building part A (2026-12-21; nothing above changed
meaning, so a reader of the fields above keeps working):
- Probe, extra fields: every alongside and target entry has `"reason"`
  (null or a plain English sentence to show as it is); disks also have
  `"blocker"` (null | `"live"` | `"too-small"`), `"reason"`,
  `"sector_size"`, `"ssd"` and `"esp"` (path of the disk's EFI partition
  or null); partitions also have `"uuid"`, `"type"` (sfdisk's partition
  type) and `"mountpoint"`. Alongside entries also have `"fstype"`,
  `"size"`, `"used"`.
- Blocker values beyond the list above. Alongside: `"no-slot"` (an MBR
  disk with four primary partitions), `"no-esp"` / `"esp-full"` (UEFI, the
  disk's EFI partition is missing or has under 16 MB free), `"no-bios-boot"`
  (no UEFI: a GPT disk without a BIOS boot partition, or an MBR disk whose
  first partition starts before 1 MiB), `"no-table"`. Targets: `"live"`,
  `"too-small"`, and the same `no-*` / `esp-full` codes. Alongside lists
  every NTFS, BitLocker and ext2/3/4 partition of at least `min_size` (not
  only those with an `os`); Windows' recovery partition is left out.
  `"hibernated"` also covers a Linux whose swap holds a hibernation image.
- `FAILED plan <message>`: the plan was refused before anything was written
  (bad plan, unknown disk, the live stick, a blocker, no passphrase).
- A step with nothing to do in this plan is left out (`keyfile` without
  encryption); the app must not expect every id.
- `--dry-run` prints the same STEP lines and each action as `LOG $ <command>`
  (or `LOG write <path> …`), ends with `DONE`, and writes no log. Tests and
  previews: `--probe FILE` uses a recorded probe, `--seed N` fixes the new
  UUIDs; environment overrides are listed in `kiteinstall/cli.py`.
- The `finish` step removes `/usr/lib/kite/installer` (the app, this back
  end, the scripts) and `/etc/xdg/autostart/kite-install-auto.desktop` from
  the new system.
- `fdisk` (sfdisk) is on the base list beside `os-prober`: Calamares brought
  it in through KPMcore, so it would leave the image with Calamares.

After the review (2026-12-21):
- Plan, optional `"expect"`: what the app's probe said about the chosen disk,
  `{"size", "model", "serial", "table_id", "partition": {"path", "start",
  "size", "uuid"}}` (`partition` for alongside and for formatting an existing
  partition). Every key given must equal what the disks say at run time, or
  the run ends with `FAILED plan` before anything is written. The probe's
  disks now also carry `"serial"` and `"table_id"` (GPT GUID or MBR
  signature, lower case, no "0x"). The app fills `expect` in
  (`model.make_plan(choice, disk)`).
- Alongside on an MBR logical partition (number above 4) is blocked:
  `"unsupported"`, reason "KiteOS can't be put beside a logical partition
  yet."
- A resize is never cut short: e2fsck, resize2fs, ntfsresize and the sfdisk
  that shrinks the partition have no time limit; SIGTERM, SIGINT or SIGHUP
  while one runs is noted, the tool finishes, then the run stops with
  `FAILED <id> The installer was stopped.` after its clean-up. If the app
  stops reading (its end of the pipe closed), the run goes on to its end or
  its clean-up with the log file as the record. `kite-install` holds a
  logind inhibitor for idle, sleep, shutdown, the lid and the power key.
- Other systems are looked into read-only without replaying a journal:
  ext3/ext4 `noload`, xfs `norecovery`, btrfs `nologreplay`, NTFS through
  ntfs-3g only (read-only it never replays NTFS's log).
- `finish-install` always writes EFI/debian/grub.cfg for the new system (an
  older Debian's or KiteOS's pointer is replaced), and writes the fallback
  EFI/BOOT/BOOTX64.EFI only when there is none or the one there is a shim or
  GRUB of KiteOS's or Debian's; another system's (Windows' boot manager,
  another distribution's shim) is left as it is. The EFI folder stays
  `KiteOS`, as Calamares had it (branding's `bootloaderEntryName`; KiteOS's
  Calamares set had no `bootloader.conf`, and Debian's leaves
  `efiBootloaderId` unset).

### Part B: installer app, boot menu, install mode
- `live/config/includes.chroot/usr/lib/kite/installer/kite-installer`
  (Python 3 + GTK 3 + kiteui, the mock-up's look:
  `docs/notes/own-installer-mockups/` (overview.jpg; mock.py draws each board at full size) boards 00–07); talks to part A only
  through `kite-install-run probe` / `run` (a stand-in back end with
  `KITE_INSTALL_RUN=path` for tests).
- `/usr/bin/kite-install` keeps its root/Wayland/theme set-up and starts
  `kite-installer` in place of Calamares; `--fullscreen`, `--auto`.
- Boot menu: Try KiteOS (default), Install KiteOS (`kite.install`), Try
  KiteOS (safe graphics), Utilities, for UEFI GRUB and the BIOS menu.
- Calamares leaves the image: package list, `etc/calamares/**`, hook lines.

### Part C: first-start setup (in kite-shell, version bump)
- `/usr/lib/kite/setup/kite-setup` (GTK app, boards 10–17),
  `kite-setup-cage` (like `kite-greeter-cage`, user `_kitesetup`),
  `kite-setup-apply` (root helper, run through
  `/etc/sudoers.d/kite-setup`: `_kitesetup ALL=(root) NOPASSWD:
  /usr/lib/kite/setup/kite-setup-apply`; refuses everything except
  `prepare` and `reset` unless `/var/lib/kite/setup/pending` exists).
- `kite-setup-apply prepare` (run by part A in the new system): system user
  `_kitesetup` (home `/var/lib/kite/setup`), the sudoers file, the pending
  flag, `/etc/kite/greetd.toml` with `[default_session]` =
  `kite-setup-cage` as `_kitesetup`, `kite-session-switch wayland`.
- Subcommands used by the app: `locale`, `timezone`, `keyboard`, `wifi`,
  `update`, `user`, `hostname`, `extras`, `finish`; `reset` (by hand:
  `sudo kite-setup --reset`). `finish`: the normal greetd file back,
  pending flag + sudoers file removed; the app then signs the account in
  through greetd. `kite-setup-cleanup.service` only serves `reset`.
