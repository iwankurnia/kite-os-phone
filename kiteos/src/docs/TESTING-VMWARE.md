# The VMware test bed (Windows host)

A test-only ISO and a separate VMware Workstation VM, so that a session can boot
KiteOS, run commands in it, take screenshots and try a fix live before it goes
into the code: what the Chromebook was for in v1, without the Chromebook.

**Never release the vmtest ISO.** It lets root in over SSH (with one public key,
no passwords) and carries tools a release does not. It is named
`kiteos-<version>-vmtest-amd64.iso` so it cannot be mistaken for one, and its
files are only copied into `live/config` while it is built.

## What the flavour adds

`KITE_FLAVOUR=vmtest` makes `build.sh` copy `live/flavours/vmtest/` into
`live/config` for that build (`scripts/kite-flavour.sh apply`) and remove it
again afterwards (`clean`, which also runs before *every* build, so a copy left by
an interrupted build can never reach a release). Without the variable nothing
changes: CI, `tests/run-all.sh` and release builds are as before
(`tests/test-flavour.sh` checks this).

| File (under `live/flavours/vmtest/`) | What |
|---|---|
| `package-lists/kite-vmtest.list.chroot` | `open-vm-tools` (so `vmrun getGuestIPAddress` works), `openssh-server`, `wlrctl` and `wtype` (virtual pointer and keyboard, as in `tests/rig`; `grim` is already on the ISO) |
| `includes.chroot/etc/ssh/sshd_config.d/kite-vmtest.conf` | root by public key only: no passwords, no keyboard-interactive |
| `includes.chroot/etc/systemd/system/ssh.service.d/kite-vmtest.conf` | host keys made at boot (none on the ISO, so they change every boot) |
| `includes.chroot/usr/local/bin/kite-vmtest` | the guest helper (below) |
| `includes.chroot/etc/systemd/system/kite-vmtest-awake.service` | a logind block inhibitor (idle, sleep, lid) for the whole boot, so the test VM never sleeps or suspends while the owner is away (owner, 2026-12-03) |
| `includes.chroot/etc/skel/.config/kite/idle.conf` | the test account's screen is never switched off, dimmed or locked, and the VM never sleeps (all 0, "never"; the shell turns that into Wayfire's `dpms_timeout -1`), so the VMware window is never black (owner, 2026-12-09). A VM installed before this: `kitevmw.ps1 run` with Settings › Battery's times set to Never, or the same file in `~/.config/kite/` |
| `hooks/normal/0960-kite-vmtest.hook.chroot` | enables ssh, VMware Tools and kite-vmtest-awake; fails the build if sshd would take passwords |

The public key comes from `KITE_VMTEST_PUBKEY` at build time and is written to
`/etc/ssh/kite-vmtest.keys` in the image; it is never in the repository.

Why `wlrctl`/`wtype` and not `ydotool`: they go through Wayfire's own
virtual-pointer and virtual-keyboard protocols, need no daemon and no uinput,
and pointer motion is not accelerated, so "go to the top-left corner, then move
X,Y" lands exactly. The rig has used them with the same Wayfire 0.9 since
checkpoint 2.

## Build it

From the worktree, in PowerShell 7 (Docker Desktop running):

```powershell
tests\vmware\kitevmw.ps1 build
```

It snapshots the worktree as it is (HEAD plus uncommitted and untracked files,
not ignored ones) with `git archive`, so the build sees Linux modes, symlinks and
LF endings; runs `tests/vmware/vmtest-build.sh` in the container
`kite-vmtest-build` (image `kite-vmtest-builder`, made from the local
`debian:trixie` by `tests/vmware/builder.Dockerfile`: the build tools are
installed once, not at every build), with the sources on the Docker volume
`kite-vmtest-build` at `/build` (ext4 in Docker's VM, never the NTFS worktree:
live-build needs device nodes, chroots and symlinks) and the key from
`%USERPROFILE%\.ssh\id_ed25519.pub`; copies only the ISO and its `.sha256` to
`out\` and the log to `out\vmtest-build.log`; then removes the container. The
image and the volume stay: they are the caches.

```powershell
tests\vmware\kitevmw.ps1 watch       # follow the build: /build/vmtest-build.log, stage lines timed
tests\vmware\kitevmw.ps1 build -Fresh   # drop the caches first (a full build)
tests\vmware\kitevmw.ps1 build -Keep    # leave the container for a look afterwards
```

What only the vmtest flavour does to be quicker (a release or CI build does
none of it; `tests/test-flavour.sh` checks):

- live-build's cache (`live/cache`: the bootstrap and every package) is kept on
  the volume: `lb clean` instead of `lb clean --purge`;
- Howdy with dlib and the compositor plug-ins are reused from
  `/build/cache/debs` while their sources are unchanged (a hash of
  `scripts/build-howdy.sh`, `scripts/kite-howdy/`, `kite-face`; of
  `compositor/` and `scripts/build-compositor.sh`): `KITE_DEB_CACHE` in `build.sh`;
- squashfs is packed with zstd level 3, not xz (a bigger ISO, much quicker to make).

Build times on this laptop (22 processors, Docker with 8 GB): see the table at
the end.

On a Linux host the same build is:

```bash
sudo KITE_FLAVOUR=vmtest KITE_VMTEST_PUBKEY="$(cat ~/.ssh/id_ed25519.pub)" ./build.sh
```

## Try a fix without building an ISO

Most fixes need no new ISO: put the changed files into the running live system
(they live in its RAM overlay until the next boot).

```powershell
tests\vmware\kitevmw.ps1 deploy                  # every file changed against HEAD that has a place on the guest
tests\vmware\kitevmw.ps1 deploy packages\kite-shell\usr\lib\kite\shell\kiteshell\panel.py
tests\vmware\kitevmw.ps1 restart-shell           # the shell takes Python changes at its next start
tests\vmware\kitevmw.ps1 deploy-deb kite-shell   # build the .deb from the worktree and dpkg -i it
tests\vmware\kitevmw.ps1 deploy-deb kite-wayfire-plugins   # the compositor plug-ins
```

`deploy` maps `packages/<package>/<path>` and `live/config/includes.chroot/<path>`
to `/<path>` (mode from git, or 0755 for a `#!` script; CR line endings
removed); it skips `DEBIAN/` files and anything else. `deploy-deb` is for what
only the package does: maintainer scripts (`postinst`), conffiles, a new
dependency, compiled plug-ins. Then restart what uses the change (`restart-shell`,
`run 'systemctl --user restart ...'`, `ssh 'systemctl restart ...'`), or log out
and in from the desktop.

A full ISO build is still needed for: live-build hooks
(`live/config/hooks/`), package lists (anything apt would install), the boot
menu and `includes.binary`, the installer (`usr/lib/kite/installer`) when what
you test is the installer starting fresh, and anything that must hold from the first boot
(early services, the greeter's first login). The installer unpacks the ISO's
squashfs, not the running system, so deployed files do **not** reach an installed
system: deploy into that system over SSH after it boots, or build an ISO.

## Drive the VM

```powershell
tests\vmware\kitevmw.ps1 create      # VM from the newest out\*-vmtest-amd64.iso (or -Iso X.iso)
tests\vmware\kitevmw.ps1 start       # VMware window; waits for the IP, SSH and the desktop
tests\vmware\kitevmw.ps1 run 'uname -a'
tests\vmware\kitevmw.ps1 shot C:\path\to\shot.png    # default: KiteOS-test\shots\shot-<time>.png
tests\vmware\kitevmw.ps1 click 640 400
tests\vmware\kitevmw.ps1 key super            # Start; also super+space, ctrl+alt+t, Escape, Return
tests\vmware\kitevmw.ps1 type 'hello'
tests\vmware\kitevmw.ps1 put .\kite-install /usr/bin/kite-install   # try a fix live
tests\vmware\kitevmw.ps1 get /var/log/syslog .\syslog.txt
tests\vmware\kitevmw.ps1 ssh                  # interactive root shell; ssh 'CMD' runs CMD as root
tests\vmware\kitevmw.ps1 stop [-Hard]
```

- The VM is `%USERPROFILE%\.vm_workspace\KiteOS-test\KiteOS-test.vmx`: Debian 13
  64-bit, 2 processors, 4 GB, a 32 GB SCSI (LSI Logic) disk, CD/DVD 2 (SATA) =
  the ISO, CD/DVD (SATA) = auto detect, e1000 bridged (automatic, so the guest
  gets a LAN address), USB, sound and display auto detect (3D on), BIOS, and its own
  copy of the ISO (`KiteOS-test.iso`, so a new build never fights a running VM).
  `create` again with the VM off puts a new ISO in and keeps the disk. No other
  VM is touched.
- `run` runs the command as the live user (`kite`) with the session's
  `WAYLAND_DISPLAY`, `XDG_RUNTIME_DIR`, D-Bus and `WAYFIRE_SOCKET`; `ssh 'CMD'`
  runs as root.
- Click coordinates are in the compositor's layout pixels; `shot` prints the
  image and layout sizes, which are the same unless the display is scaled.
- The live system makes new SSH host keys at every boot: the script keeps them in
  `KiteOS-test\known_hosts` only, forgets them at `start`, and forgets and retries
  once when they changed (also `forget`). Your own `known_hosts` is never used.
- Set `KITEVMW_IP` to skip asking VMware for the address.

On the guest the same commands are `kite-vmtest shot|click|move|scroll|type|key|run|env|wait`
(as root), so `ssh root@IP kite-vmtest ...` works from anywhere with the key.

## DNS during the build

The first build here (2026-12-03) failed in hook 0600 (the Fluent theme from
GitHub): `curl: (6) Could not resolve host: github.com` four times. The second
build passed that hook, and a probe of the chroot during it saw a lookup fail
and the next one succeed, with `/etc/resolv.conf` unchanged (Docker Desktop's
resolver, `192.168.65.7`). So: Docker Desktop's DNS drops out now and then for
longer than curl's three retries, not a broken chroot. The vmtest build
therefore builds once more by itself when the log shows "Could not resolve host"
(cheap with the caches), and `$env:KITEVMW_DNS = '1.1.1.1'` makes the container
use other servers. (A release-side fix would be `curl --retry-all-errors
--retry-delay 5` in that hook; not done here, it is not test-only.)

## Build times (this laptop, 22 processors, Docker with 8 GB)

| Build | Time | Notes |
|---|---|---|
| Docker, no caches, xz squashfs (2026-12-03) | 25 min | build tools, Howdy/dlib and OpenCV about 7 min, live-build 15 min |
| Docker with the tools image, live-build cache, .deb cache, zstd | not measured yet | Docker Desktop was shut down before it could run; expected to save the tools, Howdy/dlib, compositor and package downloads and most of the squashfs time |
| `deploy` of changed files | seconds | no ISO |
