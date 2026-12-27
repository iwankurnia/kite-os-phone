# KiteOS Machines: containers and virtual machines in one app

Owner's request (2026-12-21): "In this laptop I use docker desktop to manage
container/image/etc, also use vmware to run virtual. Can we make 1 app for kite
os to do that. Please do deep research and do implementation on your own. give
me the best."

**Machines** (`kite-machines`, app id `org.kiteos.Machines`) is one window for
both: what Docker Desktop's dashboard does (containers, compose projects,
images, volumes, logs, a terminal, stats, clean-up) and what VMware Workstation
does (virtual machines with their screen in a window, snapshots, suspend,
shared folders, USB, import of VMware machines). It is an opt-in KiteOS extra
(App Centre, `kite-update --add kite-machines`), never on the ISO: the engines
are a few hundred MB that most people never need.

The research behind every choice below (with sources) was done on 2026-12-21
and is summarised in "Why these engines". Facts proved on a real KiteOS are
marked in "What was tried".

## Engines

| Part | Engine | Why |
|---|---|---|
| Containers | **Podman 5.4 rootless**, reached through its Docker-compatible REST API on the user socket `$XDG_RUNTIME_DIR/podman/podman.sock` | No daemon: `podman.socket` is a passive systemd user socket, and the API service it starts exits 5 s after the last request. dockerd + containerd would run all day (~100-150 MB). Rootless: the socket gives only the person's own rights, where Docker's `docker` group is root. |
| `docker` command, compose | Debian's real **docker CLI** (`docker-cli` 26.1) and **Compose v2** (`docker-compose` 2.26), pointed at Podman by a docker **context** `kite-podman` | People coming from Docker Desktop type `docker` and `docker compose`; VS Code Dev Containers use the CLI's context too (Testcontainers does not: see "Files outside the app"). A context (not `podman-docker`'s shim) leaves room to install Docker Engine later. |
| Docker Engine | Supported when the person installed it (`/run/docker.sock`): Settings > Engine switches the app and the `docker` context | The app speaks the Docker API to either. |
| Virtual machines | **libvirt 11.3 in session mode** (`qemu:///session`) + **QEMU 10.0 / KVM** | No root, no groups, no system daemon. GNOME Boxes uses the same. libvirt runs swtpm, passt and virtiofsd for us. |
| libvirt's daemon | Our user units `kite-machines-libvirtd.socket` / `.service` run Debian's `libvirtd` (trixie has no modular daemons) with `--timeout 120` | Socket-activated: nothing runs until a VM is used, and it leaves 2 min after the last VM and client. Being a unit of its own (not a child of the app) lets its `ExecStop` suspend running VMs to disk before the session ends. |
| VM screen | **SPICE** through spice-gtk 0.42 (`gir1.2-spiceclientgtk-3.0`), embedded in a console window, connected with `virDomainOpenGraphicsFD` (`<listen type='none'/>`) | Clipboard, automatic resolution, sound, USB redirection and file drag and drop (spice-vdagent in the guest). No TCP port. |
| VM network | **passt** user-mode networking with port forwards | NAT that "just works" without root, as VMware's NAT. |
| New VM defaults | **libosinfo** (`gir1.2-libosinfo-1.0`, osinfo-db 2025-06) | Detects the OS on an ISO and gives its RAM, CPU, disk and device defaults. |
| UEFI, Secure Boot, TPM | OVMF (`ovmf`, Microsoft keys enrolled), `swtpm` | Windows 11 needs all three. |
| Snapshots | **Our own**: `qemu-img snapshot` on the qcow2 disks + a copy of the NVRAM + (for a running machine) a `virDomainSave` state file | libvirt 11.2/11.3 cannot revert internal snapshots (fixed in 11.4, not backported to trixie) and is risky with UEFI. Ours works on 11.3, with UEFI, and keeps the machine's state. |

## Layout (1366 x 768 first)

One window, `kiteui.Window` with a side bar (`kiteui.SideLayout`):

- **Search** (Ctrl+K, `ui_find.py`) over everything there is; the pages; at the foot **Settings** and the engine
  (`ui_foot.py`: its state, what runs, and pause/resume/stop all, restart, free up space). The foot asks nobody: pages
  tell what they hear (`Context.tell`).
- **Overview** (`overview.py`): tiles (containers, machines, processor, memory, disk), what needs a look
  (`details.attention`), what runs with its use now, the disk by kind, the last day's events, ready-made examples.
- **Containers** (`ui_containers.py`, `ui_table.py`): a table with columns to choose and sort by, ticks and bulk actions,
  processor and memory of each and together; compose projects (`com.docker.compose.project`, else
  `io.podman.compose.project`) as a line that opens. A container's page (`ui_container_detail.py`): **Logs**, **Inspect**
  (groups or JSON), **Mounts**, **Terminal** (VTE running `podman --url SOCKET exec -it`), **Files** (`files.py`,
  `ui_files.py`), **Stats**. A project's page (`ui_project.py`): the logs of all its containers as one, its file.
- **Images** (`ui_images.py`): Pull, Docker Hub search, Run, Push, tags, to and from a file, bulk delete; a page with
  layers, what it runs, and the containers made from it.
- **Volumes** (`ui_volumes.py`): sizes, the files in one, clone, empty, export, import, bulk delete.
- **Networks** (`ui_networks.py`): create, delete, connect and disconnect.
- **Builds** (`builds.py`, `ui_builds.py`): builds from a folder with a Dockerfile, and their history.
- **Virtual machines**: a tile per VM (its last screen as a thumbnail, its
  state), New virtual machine, Import from VMware. A VM opens a detail page:
  Start/Open screen, Pause, Suspend, Shut down, Snapshots, Settings (name,
  processors, memory, disks, CD/DVD, network and port forwards, shared folder,
  firmware, TPM, 3D), Clone, Delete.
- **Settings**: container engine, storage, start containers at sign-in,
  Battery saver behaviour, ports below 1024, Docker command context.

A running VM's screen is its **own window** ("Debian 13 — Machines"), as
Hyper-V's VMConnect and Boxes do, so it has its own taskbar entry, Alt+Tab and
full screen; its title bar holds Pause, Restart/Shut down, Snapshot, USB
devices, Send keys (Ctrl+Alt+Del …), Full screen.

### Decisions of 25 December 2026 (Docker Desktop's options; the whole comparison: docs/audit/machines.md)

- **Files of a running container** are listed by `find` and `stat` in it. One that is stopped, or has no shell, is read
  as the tar the engine makes of it, once. Files go in and out by the engine's archive calls, which name root as the
  owner of everything: after a file is saved in a running container its owner is put back (`chown`).
- **Files of a volume** are reached through a small container of the app's own (`files.Helper`: label
  `org.kiteos.machines.helper`, no network, removed with the page, ends by itself after 30 minutes, never listed; with Podman not `AutoRemove`, which would take a
  volume without a name along, so `clear_helpers` removes what is left over at the next start). It is
  made from a busybox or alpine image that is here, else busybox (4 MB) is pulled. A rootless volume may belong to
  accounts only the engine can act as.
- **Long work** gets an `engine.Stopper` from its dialog (`ui_dialog.job`): `check()` between steps, streams put in it are closed by
  Cancel, `hold()` before a step that must not be left half done.
- **Nothing is deleted by force** but a running container the person chose; what else goes with it is said first.
- **Limits** go through the engine's update call. With Podman 5.4.2 and crun 1.21 "no processor limit" (-1), also when only
  the memory is changed, came out as **1 % of one processor**; Machines therefore always says every processor there is.
  Podman shows the new limits of a stopped container only once it runs, so they can be changed while it runs only.
- **Use of every container** is Podman's own `/libpod/containers/stats` stream (its Docker-like one comes every 5 s, for one
  container); Docker is asked for each container in rounds.
- **Builds**: the engine has no history, so Machines keeps its own in `~/.local/state/kite/machines/builds` (50 of them). A
  build is a process of its own that writes its log and its end, so it goes on when the window is closed.
- **Pushing** uses what `docker login` keeps in `~/.docker/config.json`; Machines itself takes no passwords.
- **A mirror for Docker Hub** is a file of Machines' own in `~/.config/containers/registries.conf.d`.

## Battery (CLAUDE.md "Battery first")

- Nothing runs while nothing is used: `podman.socket` and
  `kite-machines-libvirtd.socket` are passive sockets; the API service exits
  after 5 s, libvirtd after 120 s with no VM.
- The window listens to the engines only while it is open (one `/events`
  stream for containers, libvirt lifecycle events for VMs); stats and VM
  thumbnails only for the page on screen. The numbers of the Containers list
  and the Overview come every 2 s, every 5 s in Battery saver. Measured on
  the Fujitsu with 4 containers: 7 ms of processor time a second for Podman's
  service and 7 for the app; 1 to 3 ms each on a page without numbers. While a
  build runs and Builds is on screen its log is read every half second.
  A window that is minimised or on another desktop is not told so on Wayland;
  it only gets no more frames. After 10 s of numbers without one the page
  closes its streams, and the first frame opens them again
  (`MachinesWindow.sampled`).
- Settings > Battery saver: "Pause virtual machines" and "Stop containers"
  when Battery saver turns on (both off by default), started again when it
  turns off. Done by a user path unit on `/run/kite/power` (systemd's inotify:
  no process while idle), enabled only while one of the two is on.
- Session end and shutdown: `kite-machines-libvirtd.service`'s `ExecStop`
  suspends running VMs to disk (libvirt managed save) so nothing is lost;
  they resume at their next start.
- Containers stop at sign-out (no linger). Containers with a restart policy
  start again at sign-in only when "Start containers at sign-in" is on
  (`podman-restart.service`, a one-shot).

## Package

`packages/kite-machines`: `Depends` lists everything (KiteOS installs without
Recommends): podman and its runtime pieces (crun, conmon, fuse-overlayfs, netavark, nftables
(netavark fails without nft), aardvark-dns, passt, uidmap, catatonit, buildah,
dbus-user-session), docker-cli, docker-compose, libvirt-daemon,
libvirt-daemon-driver-qemu, libvirt-daemon-log, libvirt-clients, python3-libvirt,
gir1.2-libvirt-glib-1.0 (libvirt's events on the GLib main loop, no thread),
qemu-system-x86, qemu-utils, qemu-system-modules-spice, ovmf, swtpm, swtpm-tools,
virtiofsd, gir1.2-spiceclientgtk-3.0, gir1.2-libosinfo-1.0, osinfo-db,
gir1.2-vte-2.91. Never `libvirt-daemon-system` (it starts the system
daemon at boot).

Files outside the app:
- `/etc/containers/registries.conf.d/50-kite-machines.conf`: `docker.io` as the
  search registry, so `nginx` means Docker Hub's nginx as in Docker.
- `/usr/lib/systemd/system/user@.service.d/50-kite-machines.conf`: the cpu,
  cpuset, io, memory and pids controllers delegated, so limits and stats work
  rootless.
- `/usr/lib/systemd/user/podman.socket.d/50-kite-machines.conf`: Podman's API also as `$XDG_RUNTIME_DIR/docker.sock`,
  a rootless Docker Engine's name for it, as a link the socket unit makes (no process). Testcontainers looks for
  `/var/run/docker.sock` and then for this name; it reads neither the docker command's context nor `podman.sock`
  (its .NET sources, 3.10.0 and 4.16.0). A Docker Engine of the person's own keeps the name.
- `/usr/lib/systemd/user/kite-machines-libvirtd.{socket,service}` (`libvirtd --timeout 120 --config
  /usr/share/kite/machines/libvirtd.conf`: no keepalive pings, which would wake it every 5 s per client;
  `LimitCORE=0:infinity`, because libvirt raises QEMU's core limit and a hard limit of 0 makes a
  start fail), `kite-machines-power.{path,service}`.
- `postinst`: subuid/subgid ranges for every person who has none; enables the
  two user sockets for everyone (`systemctl --global enable`); `kvm` group for
  people when `/dev/kvm` is not world-usable.

## Why these engines (research, 2026-12-21)

Containers: Podman 5.4.2 (trixie) has no resident daemon; its compat API (Docker
API 1.40/1.41) covers containers, images, volumes, networks, events, logs,
stats, exec, build and search; docker-compose v2 and the docker CLI work against
it through `DOCKER_HOST` or a context. Debian sets no unqualified-search
registry (a bare `nginx` fails), and rootless needs subuid ranges and cgroup
delegation. Podman Desktop is Electron; Pods (GTK 4.18) cannot be used on GTK 3;
Cockpit needs a daemon and a browser.

VMs: trixie's libvirt 11.3 has only the monolithic libvirtd; session mode runs
it per user. passt networking (libvirt 9.0+) and unprivileged virtiofs (10.0+)
work in session mode. Internal snapshot revert is broken in 11.2/11.3 (fixed in
11.4). libmks (GNOME's future display) is GTK 4 only and not in Debian; Boxes 48
in trixie still uses spice-gtk. virtio-win (Windows drivers) is not in Debian:
the app downloads it from fedorapeople.org only when asked.

## What was tried

**On 25 December 2026, with a real rootless Podman 5.4.2** of the audit's own (storage, run folder, locks and settings apart
from the owner's), the app in a private desktop (tests/desk): see docs/audit/machines.md for what was pressed. Below:
the first trials.

On 2026-12-21, from the Windows laptop. This laptop has **no KVM anywhere**:
Hyper-V (Docker Desktop, WSL) stops VMware from passing VT-x through. So every
virtual machine ran in QEMU's software mode (TCG). KVM speed, idle power and
Windows guests need a real KiteOS laptop.

**A live KiteOS 2.1.74 in VMware** (the vmtest ISO, 8 GB, packages installed
into its RAM overlay):
- The 70 packages of `Depends` install with no Recommends: 121 MB download,
  506 MB on disk.
- postinst gave the live account subordinate ids, enabled `podman.socket` and
  `kite-machines-libvirtd.socket` globally and started both at once.
- **Idle:** with the app closed, no engine process runs. Podman's API leaves
  5 s after its last request. libvirtd (started by our socket, `Type=notify`
  accepted, in its own unit's cgroup) left by itself after its 120 s timeout.
- **Containers:** `docker` (Debian's docker-cli 26.1) talks to Podman through
  our hand-written `kite-podman` context. `docker run alpine` works (the short
  name resolved through our registries drop-in), as do `docker compose up -d`
  of nginx + redis (labels `com.docker.compose.project`, nginx answered on
  :8080) and `docker build`.
- The live session keeps home on overlayfs, where Podman's overlay storage
  cannot start (`podman.service` exits 125). The Containers page offers "Use
  FUSE storage" (`fuse-overlayfs`). Installed KiteOS (ext4, also inside LUKS)
  does not need it.
- **VMs:** a UEFI machine with a port forward was made by the app's own code
  and started (passt ran without root). Its screen opened in Machines' own
  window on the real Wayfire, through SPICE. The keyboard grab shows its
  "Ctrl+Alt releases the keyboard" hint.
- **Typing reached the guest** from a real kernel keyboard (uinput) but not from
  `wtype`. wtype uploads its own keymap with made-up key codes, and spice-gtk
  translates hardware key codes. This is a test-tool limit; whether KiteOS's
  on-screen keyboard can type into a VM is not tried.
- **Session end:** `systemctl --user stop kite-machines-libvirtd.service` with a
  machine running ran `kite-machines-save`. The machine was suspended to disk
  (45 MB state, "Managed save: yes") and resumed at its next start.
- **Battery saver:** with "Pause virtual machines" on,
  `echo saving > /run/kite/power` paused the running machine through
  `kite-machines-power.path` (remembered by UUID), and `echo ac` resumed it.
- Overview, Containers, Images, Volumes, Virtual machines and Settings were seen
  in the real session (`tests/rig/out/vmw-*.png`, not in git). The 67 Python
  tests pass there with real libvirt 11.3 and qemu-img (nothing skipped), and
  so does `tests/test-machines.sh`.

**In the Docker rig** (by the two builders, TCG; screenshots `ct-*` and `vm-*`):
- **Containers:** pull with progress, Docker Hub search, Run, compose up and
  down, live logs with search, a terminal (VTE), stats, inspect, mounts,
  remove unused (space freed), volumes, and the engine going away and coming
  back.
- **VMs:** a Debian 13.8 ISO downloaded (checksum from Debian's SHA256SUMS),
  detected and booted to its installer; Windows 11 settings (UEFI, Secure
  Boot, TPM); snapshots of a running machine taken, reverted with its memory
  and deleted; clone; delete; a split .vmdk imported; live CD eject; port
  forwards; a shared folder (virtiofsd without root); suspend and start
  (0.4 s each).

**Testcontainers' steps on rootless Podman** (2026-12-23, a Debian 13 container with systemd, through the
`docker.sock` link): its clean-up container (ryuk 0.6.0, not privileged) started with the link mounted as Testcontainers
mounts it, answered, and removed the container with the session's label about 10 s after the connection closed;
another container stayed. Not tried: a .NET test project itself, MySQL's image, ryuk 0.14.

**Not tried yet:**
- Anything with KVM: speed, idle wake-ups, halt-polling, hibernate with a
  running VM.
- A Windows install, and the virtio-win drivers inside it.
- 3D (virgl).
- A real USB device through SPICE.
- Mounting the shared folder inside a guest.
- Guest resize (needs spice-vdagent in the guest).
- Docker Engine as the engine.
- Pause of containers and full stats, which need the cgroup drop-in after a
  real sign-in.
- The Chromebook (4 GB): Machines is an extra, and on it the VM defaults stay
  small.