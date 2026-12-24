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

- **Overview**: what runs now (containers, VMs), disk use by images, containers,
  volumes and VM disks, the engines' state, quick actions (New VM, Run a
  container, Open a compose file, Clean up).
- **Containers**: grouped by compose project (`com.docker.compose.project`,
  else `io.podman.compose.project`); a row per container with its state, image,
  ports as links (open in the browser) and Start/Stop/Restart/Delete; a project
  row starts, stops or takes down the whole project. A container opens a
  detail page: **Logs** (follow, search, timestamps), **Terminal** (VTE running
  `podman exec -it` / `docker exec -it` with bash or sh), **Stats** (CPU,
  memory, network, disk; only while shown), **Inspect** (the JSON), **Files**
  (the container's mounts, opened in Files).
- **Images**: list, Pull (with progress), Run… (name, ports, environment,
  volumes, restart policy), Delete, Remove unused, Search Docker Hub.
- **Volumes**: list with size and the containers using them, Create, Delete,
  Remove unused, Open in Files.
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

## Battery (CLAUDE.md "Battery first")

- Nothing runs while nothing is used: `podman.socket` and
  `kite-machines-libvirtd.socket` are passive sockets; the API service exits
  after 5 s, libvirtd after 120 s with no VM.
- The window listens to the engines only while it is open (one `/events`
  stream for containers, libvirt lifecycle events for VMs); stats and VM
  thumbnails only for the page on screen. No timers.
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