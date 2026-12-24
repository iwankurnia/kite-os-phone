# Desktop lessons 6 and 9: fixes per computer as packages, graphics settings per driver

Branch `wip/desktop-quirks` (builder B, 2026-12-21). Two items from the
phone-port plan's "Lessons for the KiteOS desktop": device quirks as
packages (Droidian's per-device packages) and a per-driver graphics quirk
list (the A8 port's GSK_RENDERER=cairo on Panfrost).

## 6. Fixes for one kind of computer, as packages

### What was built

- **`kite-quirks`** (kite-system, `/usr/bin/kite-quirks`, POSIX sh): the one
  matcher everything uses.
  - `match FIELD`, `patterns FIELD`, `aliases`: is a package's `Modaliases`
    field for this computer.
  - `pick DEB...`: which .deb files in a list are fix packages for this
    computer (reads `dpkg-deb -f`).
  - `install DIR`: `dpkg -i` the matching ones from a folder (the installer).
  - `list`: the installed fix packages, `PACKAGE<TAB>this|other<TAB>summary`.
  - `mask`: switches off installed fix packages that are *not* for this
    computer (a disk moved to another computer, a cloned install) by writing
    an empty file of the same name in `/run/modprobe.d` or
    `/run/udev/rules.d`. kite-hardware runs it early at every start.
- **How a package says which computers it is for**: the control field
  `Modaliases: meta(<pattern>, ...)`, the same field and syntax Ubuntu's
  `ubuntu-drivers` reads for driver and OEM packages (OEM meta packages use
  `meta(...)` with DMI or PCI patterns). Patterns are shell globs on the
  computer's modaliases: `/sys/class/dmi/id/modalias` (`dmi:...:svn<maker>:pn<product>:...`;
  the kernel drops spaces and colons from the values) and every
  `/sys/bus/pci/devices/*/modalias`. Compared case-insensitively (makers
  change case between firmware versions). Chosen over the existing
  `vendor|product|family` pattern because it is what Debian/Ubuntu tooling
  already uses, it covers PCI devices (a fix for one GPU or sound chip) as
  well as models, and the DMI modalias carries the SKU and board too.
  **Safety:** a pattern that names nothing in particular (`dmi:*`, a field
  left as a wildcard, `pci:*`) is ignored, so a package can never be for
  every computer by mistake; a test checks every package's patterns are all
  usable.
- **Where a package may put files**: only `/usr/lib/modprobe.d` and
  `/usr/lib/udev/rules.d`, the folders where a same-named file in `/run`
  overrides it (modprobe.d(5): "Once a file of a given filename is loaded,
  any file of the same name in subsequent directories is ignored"; /etc,
  then /run, then /usr/lib). That is what makes `mask` possible. No
  maintainer scripts. Both enforced by tests.
- **First package: `kite-quirks-lenovo-83cv`** 1.0.0 (`packages/kite-quirks-lenovo-83cv/`):
  `/usr/lib/modprobe.d/kite-quirks-lenovo-83cv.conf` with the woofer fix
  `hda_model=alc287-yoga9-bass-spk-pin`. Name: the machine type 83CV is
  exactly what is matched (`pn83CV`) and is short; the description carries
  the marketing name ("Lenovo Yoga Slim 7 14IMH9 (83CV)"), which is what
  Settings shows. One package per model: later fixes for the same laptop go
  in the same package.
- **One static file names both modules.** Researched in the 6.12 kernel
  source (`kernel/module/main.c`, `unknown_module_param_cb`): an unknown
  parameter only logs `"<module>: unknown parameter '<name>' ignored"` and
  returns 0, so the module loads as usual. So the file has
  `options snd-sof-intel-hda-generic hda_model=...` (where 6.12 has it,
  checked with `modinfo -p` on this Debian 13 kernel) **and**
  `options snd-sof-intel-hda-common hda_model=...` (where it lived before).
  The robustness of kite-hardware's "the module that knows the option" stays.
  Cost: one warning line per start in the kernel log on the 83CV
  (`snd_sof_intel_hda_common: unknown parameter 'hda_model' ignored`), which
  shows in Report a problem's warnings.
- **kite-hardware** (kite-system): runs `kite-quirks mask` first (failure
  ignored), and a quirks table line may have a **fourth field naming the fix
  package** that carries the same setting. Such a line is a *stand-in*: used
  only while `/usr/lib/modprobe.d/<package>.conf` is not there. The 83CV line
  now has `kite-quirks-lenovo-83cv` there. The table and kite-hardware stay
  for anything not packaged.
- **kite-update** (kite-system): `new_quirks()` offers fix packages in the
  release that are for this computer and not installed yet, labelled
  `new, for this computer`; installed ones are updated by the existing
  `plan()` like any kite-* package. To know a package's `Modaliases` it
  downloads that .deb (a few kB, checked against `kite-packages.sha256`) and
  asks `kite-quirks match`; as root it remembers the answer per file name in
  `/var/cache/kite-update/quirks.json` (rewritten only when it changes,
  entries for files no longer in the release dropped), so the twice-daily
  root check downloads nothing again. A package that cannot be downloaded
  or read is left out with a warning; no kite-quirks means nothing offered.
  `plan()`'s signature is unchanged (tests set its `__defaults__`).
  `--repair` covers the fix packages like any installed kite-* package.
- **Installer**: build.sh moves `kite-quirks-*.deb` out of
  `packages.chroot` (live-build installs everything there, and a fix
  package installed in the image would apply on every computer) into a pool
  inside the image, `/usr/share/kite/quirks-pool` (git-ignored, like the
  firmware pool). The installer's "drivers" step runs
  `kite-quirks install /usr/share/kite/quirks-pool` in the new system
  (failure only noted, skipped if kite-quirks is missing), removes the pool
  from the new system, then `kite-drivers trim` as before.
- **Settings > Drivers / kite-drivers**: prints "Fixes for this computer:
  Lenovo Yoga Slim 7 14IMH9 (83CV) (kite-quirks-lenovo-83cv)." (and "Fixes
  for another computer, switched off here: ..."); Settings > Drivers already
  shows such lines as notes (`sysinfo.parse_drivers`), so kite-shell needs
  no change for it. The Drivers window shows the same notes.
- **Report a problem** (kite-shell `report.py`): the facts gain "Fixes for
  this computer (kite-quirks)".

### Migration (an existing 83CV install)

Decision: **keep the table line as a stand-in** rather than drop it in the
same run. An updated 83CV computer: the old kite-update installs the new
kite-system, then (as it always does after updating kite-system) re-executes
its new self with `--again`, which now sees `kite-quirks-lenovo-83cv` as
`new, for this computer` and installs it in the same run. If that second
install fails (network, power), the table line still applies at the next
start because the package's file is not there, so the woofers never go
silent. Once the package is installed, kite-hardware skips the line, so the
option is never set twice. No maintainer-script migration is needed: the
setting lives in `/run` (rebuilt every start) or in the package's own file.
After `kite-update --previous` back to the old kite-system, both the old
table line and the package's file apply: the same option twice, which the
kernel takes as one (the last value of a charp parameter wins; both are the
same).

The stand-in also keeps the **live system** on the USB stick working: it
installs no fix package, so the table gives it full sound from the first
start as before. Rule written in the table's header: a new per-model fix goes
in a fix package; a table line as well only when the live system needs it.

### kite-chromebook

Left as it is, not matched by kite-quirks. It is a family package installed
on every computer (it is in `packages.chroot`) that decides at start whether
it is on a Chromebook (and which board); matching it would mean taking it off
other computers, a behaviour change with nothing gained for the installer or
kite-update.

### Release workflow

No workflow change. `scripts/build-packages.sh` builds every
`packages/*/` (so `build-debs.sh` and `build.sh` build the new package);
`publish-debs` checksums and uploads `kite-*.deb`, which includes
`kite-quirks-*`. A test checks those lines are still there.

## 9. Graphics settings per driver

### What was built

- **Table** `/usr/share/kite/hardware/gpu-quirks` (kite-shell): five
  tab-separated fields per line: driver glob (as
  `/sys/class/drm/cardN/device/driver` names it), PCI `vendor:device` glob
  (`*` also for chips not on PCI), settings (`KEY=VALUE ...`), why, source
  link. The header lists what was checked and left out, with sources.
- **Reader** `/usr/lib/kite/shell/kite-gpu-quirks` (POSIX sh): `env` (what
  to export), `show` (the chip and every setting with where it comes from),
  `card`. The chip that counts is the one the desktop draws with: the first
  of `WLR_DRM_DEVICES`, else `boot_vga` (what wlroots itself prefers, and
  what kite-gpu / Settings > Graphics call the desktop's chip), else the card
  with a built-in screen connector (eDP, LVDS, DSI), else the first card.
- **Precedence**: a variable already in the session's environment wins
  (`/etc/environment`, environment.d, the login); then
  `~/.config/kite/gpu-quirks.conf` (`KEY=VALUE` sets any variable, `KEY=`
  switches KiteOS's setting off; lines are read, never run; anything but a
  plain `KEY=VALUE` is ignored); then the table.
- **kite-session**: before Wayfire starts (after the log is opened, so the
  settings are written to `session.log`), exports what `kite-gpu-quirks env`
  prints (keys re-validated) and names them in `KITE_GPU_QUIRK_VARS`.
  **kite-autostart** passes `KITE_GPU_QUIRK_VARS` and the names in it to
  `dbus-update-activation-environment --systemd`, so apps started by D-Bus
  or systemd get them too.
- **Where they show**: Report a problem's facts ("Graphics
  (kite-gpu-quirks)": the chip, each setting, KiteOS's reason and source or
  "yours", or "the session already has ..."), plus the session log lines.
  Report a problem was picked over Settings > Graphics: one runner call,
  no GTK work, and it is where a helper looks.

### The table's entries, and what was left out

Entries: `GSK_RENDERER=cairo` for the display adapters that have **no 3D at
all**: `simple-framebuffer` (simpledrm: nomodeset, no driver for the chip
yet), `bochs-drm` (QEMU standard VGA), `cirrus*` (QEMU Cirrus; renamed
`cirrus-qemu` in later kernels), `qxl`, `hyperv_drm`, `vboxvideo`, `ast` and
`mgag200` (server boards' video). Each was checked in the 6.12 kernel source:
none sets `DRIVER_RENDER`, so Mesa can only use llvmpipe/lavapipe. GTK 4.18's
renderer choice (`gsk/gskrenderer.c`, read at tag 4.18.6) rejects llvmpipe
and CPU Vulkan devices in its first pass and then **falls back to them**
(`get_renderer_for_vulkan_fallback`, `get_renderer_for_gl_fallback`) before
cairo, so on these adapters every GTK 4 app would load LLVM and render on the
processor; KiteOS measured software GL at 14 times the cost of cairo for
video (docs/DESKTOP2.md) and about 135 MiB of session PSS for the software
GL libraries (docs/FOOTPRINT-v1-v2.md). KiteOS's own apps are GTK 3 (cairo
already), so this affects third-party GTK 4 apps (Debian's and Flathub's).

Left out (written in the table's header):
- Intel Gen7/7.5 on Mesa's hasvk: GTK 4 drew corrupted/blank windows with
  Mesa 25.0.7 and 25.1.2 (mesa#13319, LP #2113508), but Debian's Mesa
  25.0.7-1 and later carry the revert ("Revert a bad commit which broke
  Intel Haswell"); Debian 13 has 25.0.7-2+deb13u1.
- vmwgfx with 3D (LP #2061118, GTK ngl black flicker): reported fixed in
  Mesa 24.0.5 for VMware. With 3D off it is software rendering, but the
  driver always has a render node, so it cannot be told apart; the same for
  virtio_gpu without virgl (`virtgpu_drv.c` always sets `DRIVER_RENDER`).
- Panfrost/Lima: not on an amd64 image.
- Qt (`QT_QUICK_BACKEND=software` would break apps using shader effects)
  and Chromium/Brave (own GPU blocklist): no documented need.

## Battery and cost

Nothing new runs in the background, no timer. kite-hardware's extra work at
start: one folder glob (no fix package installed: stops there, most
computers); with one installed, one `dpkg-query` and a few small reads.
kite-update: as root, one small download per new fix package file ever
seen, then nothing (the answer is cached). kite-gpu-quirks: about 13 ms of
shell at sign-in on this laptop (measured with `time`), never again. On the
adapters in the table, GTK 4 apps draw with cairo instead of LLVM-based
software GL: less memory and processor (from KiteOS's earlier rig numbers,
not measured again here).

## Tests

- `tests/test-hardware.sh`: kite-quirks (match on DMI and PCI, case,
  patterns that name nothing never match, no DMI/PCI, pick, install from a
  pool with stand-in dpkg, list, mask on/off, a file kite-quirks did not
  write left alone, no dpkg-query when nothing is installed); kite-hardware
  with fix packages (stand-in applies without the package, steps aside with
  it, runs `mask`, survives a failing kite-quirks); every
  `packages/kite-quirks-*` (name, Architecture, Depends, usable patterns,
  files only in maskable folders, no maintainer scripts); the stand-in line
  and its package agree (same options for every module; the same computers
  match: the Lenovo, another Lenovo, the Chromebook); installer dry-run
  order; build.sh pool and .gitignore; release wiring; kite-drivers' notes.
- `tests/test-system.sh`: `new_quirks` (offered for this computer, never
  for another, installed not offered again while `plan()` updates it, no
  download without fix packages, checksum mismatch and offline are warnings,
  the per-file cache, nothing without kite-quirks) and `--check --json`
  listing it beside a kite-system update.
- `tests/test-graphics.sh`: kite-gpu-quirks with made-up `/sys/class/drm`:
  the Chromebook (nothing), bochs-drm, simpledrm (not on PCI), AMD+NVIDIA
  (nothing), two chips (boot_vga wins both ways), eDP without boot_vga,
  WLR_DRM_DEVICES, no card; the environment wins, KITE_GPU_QUIRK_VARS,
  your file (other value, switched off, extra key, junk lines never run);
  malformed table settings and PCI patterns; the table's format and that it
  lists exactly the no-3D drivers; kite-session's own lines run with a
  stand-in; kite-autostart and report wiring.
- `tests/shell/test_settings_problems.py`: the facts with and without the
  two helpers.

Run here (no pytest, no shellcheck, no sudo on this laptop), each in a
sandbox (HOME/XDG_* in a scratch folder, no display, every KiteOS path
override pointed at scratch or /nonexistent): the new test-hardware.sh
sections with the harness (47 passed), the whole kite-update section of
test-system.sh (40 passed, new ones included), the new test-graphics.sh
section (27 passed), the three report tests (loaded without pytest), the
installer dry-run. `sh -n`/`bash -n` on every shell file, `py_compile` on
every Python file touched. The real `dpkg-deb` built the 83CV package and
read its `Modaliases` field back. Read-only on the real laptop:
`kite-gpu-quirks show` (card0, i915, nothing to set) and
`kite-quirks match` with the Fujitsu's own model.

## Not exercised

- shellcheck and pytest themselves (CI runs them).
- A real install from an ISO with the pool (no ISO built), a real
  kite-update from a release carrying the package, the woofers on the real
  83CV, `mask` on a real moved disk.
- GTK 4 apps on a real no-3D adapter with `GSK_RENDERER=cairo` (expected:
  they draw as before, with less memory). The CI VM test boots QEMU; if its
  display is bochs-drm (standard VGA), GTK 4 apps in it now draw with cairo.
- The systemd user manager keeps the activation environment for the
  session's lifetime; a value from an earlier session would only linger if
  the user manager outlives the sign-out (lingering).

## For the coordinator

- Version bumps: **kite-system** (kite-quirks, kite-hardware, kite-update,
  kite-drivers), **kite-shell** (kite-gpu-quirks, the table, kite-session,
  kite-autostart, report.py). **kite-quirks-lenovo-83cv** starts at 1.0.0
  (no bump needed for its first release). kite-drivers lives in kite-system.
  Optionally `Depends: kite-system (>= <new version>)` in the 83CV package,
  so `mask` is always there with it.
- No new Debian package, no workflow change, nothing new in the test
  container (dpkg-deb is already used by the package build).
- `build.sh` changed (the pool): only an ISO build exercises it.
