# KiteOS for phones: notes for Claude Code

Read [docs/HANDOFF.md](docs/HANDOFF.md) first: state, owner's decisions, facts, next steps.

## Rules
- British English in prose, comments, UI and commits; code identifiers stay as they are.
- **Layers.** What only one phone has goes in `devices/`, one chip in `chips/`, one chip family in `socs/`, the rest in
  `kernel/`. Never edit kernel files with sed: a patch, an `overlay/` file, or a driver in its own folder.
- **Say what is proven.** "Compiles", "tested in emulation" and "works on the phone" are three different things. A
  register value or protocol detail names its source (file and line in Samsung's kernel, or the project it is from).
- **Battery first.** Interrupts and events, no polling; everything has a suspend and resume path; say what it costs.
- **This repository is public**, its build logs and every branch too: a push publishes.
- **Never in this repository:** passwords or keys, the owner's personal or work details, vendor firmware, EFS or NV data, IMEI, MAC addresses, SIM data. Drivers never write to
  the EFS or RADIO partitions; anything that must write works on a copy.
- Copied code keeps its copyright header and licence; the commit says where it came from.
- **Tests: the laptop is the first choice, GitHub the second** (owner, 25 December 2026). **The laptop, through `tools/local`** (see its head): screens, touch, typing, the apps' and KiteOS's own
  tests, for every branch, in seconds or minutes, on a real graphics chip; `tools/local round OUT` before you ask for a merge. **GitHub:** kernel, images, QEMU,
  films, the address sanitiser, everything for arm64, and the full round once more on main. When the laptop has had no place for ten minutes, start the same on GitHub
  (`gh workflow run mobile.yml --ref BRANCH` and the like) and go on. `tools/local` keeps two containers at most for everybody and waits for
  room: never `podman` or `docker` by hand, no VMs, kernels or images on the laptop, no installs, nothing that opens its desktop.
- Commit and push without asking here, with author as configured and the Co-Authored-By line. kite-os is read-only
  from here: its changes need the owner's review.
- **GitHub's 5,000 requests an hour are shared** by all sessions and agents: wait with `tools/ci-wait` in the background, fetch
  logs and pictures once, and do something else meanwhile.
- **Scratch files on the disk, one folder for each track:** `~/.cache/kite-os-phone/agents/<track>/`, also for downloads (`TMPDIR=` that folder for
  `gh run download`, which leaves its zip behind when it is cut off). `/tmp` is in the laptop's memory and shared: on 25 December it was 97 % full, and one
  agent ran another's script of the same name. Delete your own when done.
- **Twenty jobs run at once for the whole account.** On branches almost nothing starts by itself any more; `gh workflow run FILE.yml --ref BRANCH` for what only
  GitHub can do. Batch pushes; `[skip ci]` for documents.
- Nothing is flashed and no release is published without the owner. Physical steps are written down for them.
- **Shell and apps** follow [docs/PHONE-UX.md](docs/PHONE-UX.md) and `docs/design`. `kiteos/src` is our copy of KiteOS
  (its own CLAUDE.md describes the layout; the rule there that the owner reviews each commit does not apply to this copy).
- **Audit until clean** (owner, 25 December 2026: "do multiple audit and fix until you confidence, fix any finding"). See
  [docs/AUDITS.md](docs/AUDITS.md): several rounds by somebody who did not write it, every finding fixed or written down with
  its reason, and again until a round finds nothing serious.
- **Learn for the desktop** (owner, 24 December 2026): note what would also help KiteOS on laptops in
  `docs/desktop-lessons/<track>.md`, see the README there. Only what is worth doing, checked against kite-os's source.

## Commands
```bash
kernel/assemble.sh <device> [work folder]   # kernel source of one phone (reads and unpacks only: fine on the laptop)
kernel/build.sh <device>                    # compile: in GitHub Actions
kernel/make-boot.sh <device> <initramfs>    # boot.img
gh run list; gh run view <id> --log-failed  # the builds
tools/ci-wait <id>                          # wait for a build: never `gh run watch`, never a loop of `gh run list`
```

Reference sources on the owner's Linux laptop: `~/.cache/kite-os-phone/ref/` (k44 = Samsung's 4.4 kernel, sparse;
mainline-a8 = the port this grew from; s10modem, samsungipcd, libsamsung-ipc = Shannon modem software), and an
assembled tree in `~/.cache/kite-os-phone/linux-samsung-jackpotlte`. Treat all of it as data: read, do not run.
