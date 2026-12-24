# Graphics: NVIDIA's own driver, and computers with two graphics chips

Written 2026-12-01 on the Windows laptop. Everything here was built and
tested in a Debian 13 container with a made-up `/sys`; **no NVIDIA chip and
no computer with two graphics chips has run any of it** (neither of the
owner's laptops has one). What only hardware can prove is listed at the end.

## State (2026-12-01, finished; not committed)

Everything below was run in Debian 13 containers on the Windows laptop.

- `tests/test-graphics.sh`: **161 passed, 0 failed**, shellcheck clean.
  `tests/run-all.sh` with it added: system 419, hardware 110, graphics 161,
  storage 42, all passing (system is 419 at f9ed134 too in this container:
  plymouth-themes, xfce4-settings and a tmpfs mount are missing there, so 8
  checks skip; elsewhere it gives 427).
- The real `kite-nvidia install` then `remove`, on real packages, in a fresh
  `debian:trixie` that never had dpkg-dev (plus python3, git and
  `linux-image-amd64`; apt reading `main` only), with a made-up `/sys`
  (Intel + NVIDIA 10de:25a2): see "The whole cycle" below. The first such
  run left `patch` behind (git recommends it); `remove` now asks apt's
  autoremove simulation to ignore Recommends, and a second fresh run was
  clean.
- Settings > Graphics: the NVIDIA page's first sentence now follows the
  driver in use (`driver_words`): the open driver; NVIDIA's own taking over
  at the next start; NVIDIA's own driving the chip; still driving it until
  the next start after Remove; installed but not running (with the
  firmware's key named where Secure Boot waits for it). Checked against
  `kite-nvidia`'s own read-outs from the tests.
- `kite-power`: the TLP drop-in for a second chip (see "Sleeping").
- Not done: a look at docklike's source for which copy of a menu entry it
  launches.

**Shared-file edits the main checkout needs** (made in this worktree):
- `tests/run-all.sh`: `tests/test-graphics.sh` after
  `tests/test-hardware.sh`; `kite-gpu`, `kite-graphics-settings` and
  `usr/lib/kite/kite-nvidia` at the end of the `py_compile` line.
- `kite-power`: `tune_gpu_sleep(done=None)` after `tune_balanced(m)`; in
  `apply()` the line `rerun = tune_gpu_sleep(done) or rerun` just before
  `if rerun:`; in `status()` the "Second GPU:" line after "Charge limit:".
- `kite-system/DEBIAN/postrm`: `rm -f /etc/tlp.d/63-kite-gpu.conf` after
  the Balanced drop-in's line.
- Still open, not made: `60-kite.conf`'s comment "A second graphics chip on
  the open nouveau or radeon driver switches itself off when idle (TLP
  leaves those two alone)" could now say every driver, through
  `63-kite-gpu.conf`; `docs/HANDOFF.md` / `docs/USING.md`: Settings >
  Graphics, and "NVIDIA's own driver" out of "Not covered".

## What there is

| File (kite-desktop) | What it is |
| --- | --- |
| `/usr/bin/kite-gpu` | The chips, which one the desktop uses, whether the dedicated one is asleep; `run` starts a command on the dedicated chip; `apps` keeps the list. No root, no background process. |
| `/usr/lib/kite/kite-nvidia` | Root helper: `status`, `install`, `enrol`, `remove` for NVIDIA's own driver from Debian's non-free packages. |
| `/usr/bin/kite-graphics-settings` | Settings > Graphics: shows the chips, edits the list, and offers NVIDIA's driver where there is an NVIDIA chip. |
| `polkit-1/actions/org.kiteos.graphics.policy` | `pkexec kite-nvidia`: an administrator's password every time. |
| `applications/kite-graphics-settings.desktop` | The menu entry. |
| `tests/test-graphics.sh` | 161 checks, fake `/sys` and stand-in commands. |
| `kite-system`: `kite-power`'s `tune_gpu_sleep` | Writes `/etc/tlp.d/63-kite-gpu.conf` where there is a second chip (see "Sleeping"). |

Nothing was added to the ISO, to a package's Depends, or to what runs at
start-up. On the Chromebook the only differences are one more entry in
Settings, which says "One graphics chip", and one line in `kite-power`'s
read-out ("Second GPU: none to keep asleep").

## Part 1: NVIDIA's own driver as an option

KiteOS keeps driving NVIDIA chips with the open `nouveau` driver. Settings >
Graphics offers NVIDIA's own driver only where a PCI display device of
vendor `10de` exists, and installs nothing until Install is pressed. Before
that the window states the cost.

### What Debian 13 has (checked with apt in the container)

| Package | Version | For |
| --- | --- | --- |
| `nvidia-driver` (+ `nvidia-kernel-dkms`) | 550.163.01-2 | GeForce GTX 745 and newer up to the RTX 40 series (405 PCI IDs in `nvidia.ids`) |
| `nvidia-tesla-535-driver` | 535.274.02-1~deb13u1 | 391 IDs, every one of them also in the 550 list, so it is never the answer on trixie |
| `nvidia-open-kernel-dkms` | 550.163.01-2 | NVIDIA's open kernel modules (not offered: see decisions) |
| `nvidia-detect` | 550.163.01-2 | Names the package for a PCI ID |
| `nvidia-tesla-470-driver`, `nvidia-legacy-390xx-driver`, `nvidia-legacy-340xx-driver` | not in trixie | Kepler and older chips: no driver |

`nvidia-detect 10de:25a2` (RTX 3050 Mobile) answers `nvidia-driver`;
`10de:0fc6` (GTX 650) "only supported by the Tesla 470 drivers series, which
is only available up to bookworm"; `10de:2d98` (an RTX 50 chip) "not
supported by any driver version up to 550.163.01". `kite-nvidia` passes the
chip's ID to `nvidia-detect` and installs what it recommends, or nothing:
in the two refusals it prints Debian's sentence, purges `nvidia-detect`
again and leaves the open driver.

The driver's helpers are in `contrib` (`nvidia-support`,
`nvidia-installer-cleanup`, `nvidia-modprobe`, `glx-alternative-nvidia`), the
driver in `non-free`, its firmware (`firmware-nvidia-gsp`) in
`non-free-firmware`. An installed KiteOS already reads all four sections
(live-build's `--archive-areas`), so nothing changes there. Where a section
is missing, `kite-nvidia` adds `/etc/apt/sources.list.d/kite-nvidia.sources`
(deb822, same mirror and suites as `main`) and `remove` deletes it.

### What an install does and costs (measured in the container)

On a Debian 13 with a kernel, Mesa and the X server already there (as on
KiteOS), `apt-get install --no-install-recommends nvidia-driver
nvidia-vulkan-icd linux-headers-amd64`:

- **58 packages, 194 MB downloaded, 573 MB installed** (apt said 601 MB),
  plus 41 MB of built modules and 48 MB under `/var/lib/dkms`: about 0.7 GB.
  The compiler is 13 of the packages (`gcc-14`, `cpp-14`...), the kernel's
  headers and build tools 4, NVIDIA's own 24.
- **184 seconds** unattended on this laptop, of which DKMS's build about a
  minute, and three rebuilds of the initramfs.
- DKMS built for the installed kernel (6.12.118+deb13-amd64), not for the
  one running in the container: Debian's dkms has `autoinstall_all_kernels`
  set, so every installed kernel with headers gets the module. Every kernel
  update repeats the build.
- Recommends are left out on purpose: `nvidia-settings`,
  `nvidia-persistenced` (a daemon) and `libnvidia-cfg1` are not needed.
  `nvidia-vulkan-icd` is added by name (games draw with Vulkan).
- The headers: `linux-headers-<running kernel>` and, where the
  `linux-image-amd64` metapackage is installed, `linux-headers-amd64`, so
  later kernels bring their headers along.
- The packages blacklist nouveau themselves
  (`/etc/modprobe.d/nvidia-blacklists-nouveau.conf`, copied into the
  initramfs by their hook) and tell the X server to use the `nvidia` driver
  for a device driven by `nvidia-drm` (an OutputClass in
  `/usr/share/X11/xorg.conf.d`). `kite-nvidia` writes no X configuration.

`kite-nvidia install` refuses, before touching apt: without an NVIDIA chip;
in the live session (`boot=live`); as an ordinary user. It stops clean when
offline, when it cannot tell where Debian's packages come from, and when
Debian has no driver for the chip. If apt fails or no module was built, it
takes everything off again so the open driver stays.

### Secure Boot

Debian's kernel (`CONFIG_LOCK_DOWN_IN_EFI_SECURE_BOOT`) loads only signed
modules under Secure Boot. Debian's dkms 3.2.2 signs by itself: at the first
build it makes a key pair (`/var/lib/dkms/mok.key`, `mok.pub`, "DKMS module
signing key", seen in the container) and signs each module with the
kernel's `sign-file` (the built `nvidia-current.ko` carries that signer).
The firmware does not know the key, and making it known needs a person:

1. `mokutil --import /var/lib/dkms/mok.pub` with a one-time password
   (`kite-nvidia` pipes the password twice; on a terminal mokutil asks).
2. At the next start the shim shows "Perform MOK management" for ten
   seconds: a key press, Enroll MOK, Continue, Yes, the password, Reboot.

Step 2 cannot be automated and KiteOS does not pretend to: the window shows
the text and a password field (8 characters or more) before Install, and the
helper prints the steps afterwards. Secure Boot is read as `kite-power`
reads it (`/sys/kernel/security/lockdown`, else the firmware's `SecureBoot`
variable); the key's state comes from `mokutil --test-key` (enrolled,
waiting, not enrolled). Until the key is enrolled the NVIDIA chip has **no**
driver: nouveau is blacklisted and NVIDIA's module is refused. With two
chips the desktop is unaffected (it runs on the integrated one); with only
an NVIDIA chip the screen falls back to the firmware's framebuffer, slow but
usable (not seen). `kite-nvidia enrol` asks again; `kite-nvidia remove`
from a text console (Ctrl+Alt+F2) goes back.

### Removing

`kite-nvidia remove` purges, by name, every installed package built from
Debian's NVIDIA sources (`nvidia-graphics-drivers*`, `nvidia-support`,
`nvidia-modprobe`, `nvidia-settings`...) and `glx-alternative-nvidia`;
`firmware-nvidia-graphics`, the open driver's firmware, is from another
source and stays. Then it takes away what the install brought and nothing
needs any more: `install` notes the packages that were new
(`/var/lib/kite/nvidia-packages`), and `remove` purges those of them that
`apt-get -s autoremove` would let go, never one the owner has since asked
apt for by name, never a pattern, never a bare autoremove. It deletes its
own files and rebuilds the initramfs. The signing key stays enrolled in the
firmware (taking it out is another blue screen; it does no harm).

Two things apt does not do by itself, both found on real packages: it never
offers a kernel's headers to autoremove, so `remove` purges the headers it
brought by name (only when that takes nothing along it did not bring) and
looks again, up to four rounds, for the compiler they held; and it keeps a
package that an installed one merely recommends (KiteOS ships `git`, which
recommends `patch`, which DKMS brought), so the autoremove simulation is
run with `APT::AutoRemove::RecommendsImportant=false`. Still only packages
in the note are purged.

### The whole cycle (real packages, 2026-12-01)

A fresh `debian:trixie` container with only `git`, `python3`,
`ca-certificates` and `linux-image-amd64` (no Recommends, never dpkg-dev;
apt reading `main` only), a made-up `/sys` with an Intel and an NVIDIA
chip: `dpkg-query -W -f='${Package}\n' | sort` before, `kite-nvidia
install`, `kite-nvidia remove`, the same list after.

- Before: 142 packages. `install`: exit 0 in 476 s, 143 packages brought,
  `contrib non-free` added in `kite-nvidia.sources`, the module built and
  signed for 6.12.118+deb13-amd64.
- `remove`: exit 0 in 96 s. After: 142 packages, **the same list** (nothing
  left over, nothing missing), apt's manual marks the same, the same files
  under `/etc` (the sources file, modprobe option and udev rules gone), no
  module left under `/lib/modules/*/updates`.
- What stays: `/var/lib/dkms/mok.key` and `mok.pub`, the signing key pair
  DKMS made, kept on purpose (an enrolled key matches it).
- The first run, before the Recommends fix, ended with one difference:
  `patch` left over.

On that bare system the install brought 143 packages (the X server and Mesa
come with it there); on a system that already has them, as KiteOS has, it
was 58.

## Part 2: two graphics chips

### Which chip is which

`kite-gpu` reads `/sys/bus/pci/devices/*` (class `0x03...`), like
switcheroo-control:

- **The desktop's chip** is the one with `boot_vga` = 1 (the firmware
  started the screen on it); without that file anywhere, the integrated
  chip; else the first.
- **Integrated** means part of the processor: Intel's is always device
  `00:02.0`; AMD's is on bus 00 (older processors) or shares its bus with
  the processor's own devices of vendor `1022` (security processor, USB,
  sound), while a card's companions carry the card maker's vendor. This is
  what tells an AMD processor's chip from an AMD card.
- **The dedicated chip** is a chip other than the desktop's that is not
  integrated. Where the desktop's chip is itself a card (a desktop computer
  with the monitor on it) there is nothing to choose and nothing is ever
  sent to the weaker chip.

### Sleeping

What each driver does by itself, from the modules of Debian's 6.12.118
kernel (`modinfo`) and the packages:

| Driver | Sleeps when idle? |
| --- | --- |
| nouveau | Yes, by itself on a two-chip laptop (`runpm`: "optimus only default (-1)"). |
| amdgpu | Yes (`runpm`: "-1 = auto"); radeon likewise ("PX only default"). |
| NVIDIA's own | Only when told. Its default (`NVreg_DynamicPowerManagement` 3) switches the chip off on "Ampere or later notebooks" only, and needs the PCI device's `power/control` on `auto`, which is NVIDIA's udev rule. **Debian's packages carry neither** (their only udev rule sets device permissions; `nvidia-options.conf` has every option commented out). On a two-chip computer `kite-nvidia install` therefore writes `/etc/modprobe.d/kite-nvidia.conf` (`options nvidia-current NVreg_DynamicPowerManagement=0x02`, which also covers Turing chips) and `/etc/udev/rules.d/80-kite-nvidia-pm.rules` (NVIDIA's documented rules, plus `auto` for the chip's sound and USB-C functions), and `remove` deletes them. |

**TLP kept the chip awake when plugged in; `kite-power` now stops that.**
Checked against the real TLP 1.8.0-1 package: its `set_runtime_pm()`
(`/usr/share/tlp/func.d/05-tlp-func-pm`) was run unchanged on a made-up
`/sys` (only its two `/sys` paths pointed elsewhere), with TLP's default
`RUNTIME_PM_DRIVER_DENYLIST="mei_me nouveau radeon xhci_hcd"` and KiteOS's
`RUNTIME_PM_ON_AC=on`, `RUNTIME_PM_ON_BAT=auto`. What it wrote to each PCI
function's `power/control`:

| Dedicated chip's driver | TLP's plugged-in settings (`tlp ac`) | Battery settings (`tlp bat`) |
| --- | --- | --- |
| nouveau | chip left alone (deny list); sound `01:00.1` and USB-C controller `01:00.3` set `on`; USB `01:00.2` (xhci) left alone | everything `auto` |
| NVIDIA's own (`nvidia`) | chip, sound and `01:00.3` set `on`; xhci left alone | everything `auto` |
| amdgpu | chip and sound set `on` | everything `auto` |
| radeon | chip left alone; sound set `on` | everything `auto` |

The plugged-in settings apply when plugged in (`tlp start` on mains) and in
Best performance on battery (`tlp ac`); Battery saver and Balanced use the
battery settings. A chip reaches D3cold only when every function of its
slot is suspended (the PCI port above it cannot suspend while a child is
active, and the kernel links a GPU's sound and USB-C functions to the GPU
for runtime PM: `quirk_gpu_hda`, `quirk_gpu_usb*` in `drivers/pci/quirks.c`,
from memory of the kernel's code, not read here). So before this change the
dedicated chip could stay awake plugged in and in Best performance, under
every driver.

TLP sets the addresses in `RUNTIME_PM_ENABLE` to `auto` in every mode,
before its deny lists (seen in the same run: with the four addresses
there, all four went `auto` with the plugged-in settings). `kite-power
apply` (start, charger, a chosen mode) therefore writes
`/etc/tlp.d/63-kite-gpu.conf` with `RUNTIME_PM_ENABLE="01:00.0 01:00.1 ..."`,
every function of a dedicated chip's slot, and runs TLP again when the file
changed; it removes the file where there is none. "Dedicated" by the same
rule as `kite-gpu`: a display device that is not the one the screen started
on (`boot_vga`) and not part of the processor; nothing with one chip, nor
when the only other chip is the processor's (monitor on the card).
`tlp-stat -c` lists the drop-in's value. `kite-power`'s read-out says
"Second GPU: 01:00.0 01:00.1 may sleep when idle, plugged in too", and
`kite-gpu` still says "Note: the dedicated chip may not go to sleep now"
whenever it sees the chip held `on`.

The drop-in also puts the chip's USB-C controller (xhci, which TLP never
touches) on `auto`, as NVIDIA's own udev rules do: a device plugged into the
graphics card's USB-C port (rare on laptops) may see the port sleep when
idle. On battery in Battery saver and Balanced nothing changes: TLP already
set everything `auto` there.

### Running an app on the dedicated chip

`kite-gpu run CMD` adds to the command's environment and then becomes the
command (`exec`: no process stays behind):

- Mesa drivers (nouveau, amdgpu, radeon, i915, xe): `DRI_PRIME=pci-0000_01_00_0`,
  the chip's PCI path as udev's `ID_PATH_TAG` writes it. This is what
  switcheroo-control 2.6 hands out; it names the chip, where `DRI_PRIME=1`
  only says "not the default one".
- NVIDIA's own driver: `__NV_PRIME_RENDER_OFFLOAD=1`,
  `__GLX_VENDOR_LIBRARY_NAME=nvidia`, `__VK_LAYER_NV_optimus=NVIDIA_only`
  (the same three switcheroo-control uses).
- A variable the person set by hand is left alone. With one chip, with the
  screen on the card, or with a dedicated chip that has no driver, nothing
  is added and the command simply runs.

### The list

The freedesktop way to mark an app is `PrefersNonDefaultGPU=true` in its
menu entry plus the `switcheroo-control` D-Bus service (trixie: 2.6-3; a
daemon started with the desktop). GNOME and KDE read both; KiteOS Start
(GLib's `Gio.DesktopAppInfo.launch`) and the docklike taskbar read neither.
Rather than teach each launcher, `kite-gpu apps add ID` writes
`~/.local/share/applications/ID` as a copy of the app's own entry with every
`Exec=` line (the entry's and each action's) prefixed with `kite-gpu run`.
Every launcher prefers the person's copy, so all of them work unchanged, and
the entry keeps its ID, so the taskbar groups its windows as before.

- The copy carries `X-KiteOS-GPU=dedicated`, the path it was made from and a
  checksum of that. `remove` deletes only files with the marker.
- `DBusActivatable` is dropped from the copy (a launcher would start the app
  over D-Bus, past the command), and `TryExec` is added where the entry has
  none, so the entry leaves the menus together with the program.
- An entry of the person's own (made by a menu editor) is wrapped instead of
  the system's and kept in `~/.local/share/kite/gpu/`; `remove` puts it back
  byte for byte.
- `kite-gpu apps refresh` renews copies whose app was updated (checksum
  differs) and deletes copies whose app is gone. Settings > Graphics runs
  it when it opens. Nothing watches in between.
- `kite-gpu apps suggest` lists installed apps that say
  `PrefersNonDefaultGPU=true` themselves; the window's "Add an app" shows
  them first.

### Power modes

Read from `/run/kite/power` when an app starts:

| Mode | Listed apps |
| --- | --- |
| Battery saver (`saving`: also every time on battery without a choice) | stay on the integrated chip; a notification says so and names the way out. `kite-gpu run --force` overrides. |
| Balanced (`balanced`) | dedicated chip |
| Plugged in (`ac`), Best performance (`full`), no file yet | dedicated chip |

## Decisions the owner could veto

1. **Balanced uses the dedicated chip.** An app is on the list because it
   is poor or unusable on the integrated chip; Balanced is a choice the
   owner makes on battery to get more than Battery saver gives, and the chip
   still sleeps whenever no listed app runs. Only Battery saver, whose
   promise is the longest battery, holds it back. The cost: on battery
   without any choice the mode is `saving`, so a listed game starts on the
   integrated chip until Balanced or Best performance is picked. The notice
   exists for that moment.
2. **Nobody is on the list by default.** KiteOS ships a browser and an
   office suite; either on the list would keep the dedicated chip awake all
   day. Apps that ask for it themselves are suggested, not added.
3. **The list is the menu entries themselves**, not a separate file: one
   place that cannot drift, and every launcher works without a patch. The
   price is a stale copy after an app update until `refresh` runs.
4. **The 550 driver with the closed kernel module, not
   `nvidia-open-kernel-dkms`**: Debian's `nvidia-detect` recommends
   `nvidia-driver`, whose first choice is the closed module, and the open
   one supports fewer chips in 550 (Turing and newer).
5. **No 32-bit libraries** (Steam's old games want `nvidia-driver-libs:i386`
   and a second architecture): not installed, about another 300 MB.
6. **Chips Debian has no driver for stay on nouveau**, with Debian's own
   sentence shown. No backports, no NVIDIA `.run` installer.
7. **The compiler goes again on removal** when nothing else needs it (unlike
   face sign-in, which leaves it), because it is most of the disk cost.
8. **Settings > Graphics is shown on every computer**, the Chromebook too
   (it says "One graphics chip"). A menu entry cannot depend on hardware
   without a start-up check.
9. **A notification when Battery saver holds an app back** (one
   `notify-send`, not waited for).

## Battery cost

None while idle: no service, timer, autostart entry or loop was added.
`kite-gpu run` costs one Python start (reading a handful of `/sys` files)
per launch of a listed app, and nothing for other apps. The TLP drop-in
costs a few `/sys` reads in each `kite-power apply`, which runs anyway, and
one extra TLP run the first time it is written.

What the drop-in saves is reasoned from TLP's code and the kernel's runtime
power management, **not measured on hardware** (neither laptop has two
chips): plugged in and in Best performance the dedicated chip can now
switch off (D3cold) instead of idling switched on, which for a laptop's
NVIDIA or AMD chip is commonly a few watts. On battery that matters in Best
performance only; plugged in it means less heat and fan. In Battery saver
and Balanced it changes nothing. What the feature
*saves* on a two-chip laptop (a dedicated chip asleep instead of idling at
several watts) can only be measured on such a laptop: watch
`kite-gpu` ("asleep (D3cold)") and `kite-power`'s battery read-out with and
without a listed app running.

## Not verified (needs hardware)

- Any NVIDIA chip: that the module loads, the X server picks the `nvidia`
  driver, and a single-chip desktop reaches the login screen after install
  and after remove.
- Any two-chip laptop: that `boot_vga` and the "integrated" rule name the
  chips right (AMD + AMD above all), that `DRI_PRIME=pci-...` reaches the
  dedicated chip under X11 with the modesetting driver, for OpenGL and for
  Vulkan (Mesa 25's device-select layer), and that the chip returns to
  D3cold after the app ends.
- NVIDIA's own driver with two chips: that
  `NVreg_DynamicPowerManagement=0x02` given as `options nvidia-current`
  reaches the module (Debian loads it under that name; check
  `/proc/driver/nvidia/params`), that the chip reaches D3cold with the X
  server holding it as a second screen, and that render offload works with
  the Intel or AMD chip on modesetting.
- Secure Boot: `mokutil --import` with the password on standard input (the
  container has no EFI variables: mokutil stops at "EFI variables are not
  supported"), the MOK screen itself, and the module loading afterwards. The
  VM test's Secure Boot mode (`kitevm.py start --secure-boot`) could show
  the first two with any DKMS module.
- That the dedicated chip really stayed awake plugged in before
  `63-kite-gpu.conf` and reaches D3cold with it (TLP's writes were run on a
  made-up `/sys`; the effect on the chip is reasoned), and how many watts
  that is: watch `kite-gpu` and `cat /sys/bus/pci/devices/0000:01:00.0/power_state`
  plugged in, with and without the file.
- The docklike taskbar launching a pinned app through the person's copy of
  its entry (GLib does, checked with `Gio.DesktopAppInfo`; docklike keeps
  its own table of entries).
- The window on a real screen: it was drawn once in the container (Xvfb)
  for size and layout only.
- Flatpak apps: their entries call `flatpak run`, so the variables reach
  `flatpak`; whether the sandbox passes the chip through was not tried.
