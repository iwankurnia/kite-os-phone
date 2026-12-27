# Audit: Machines, second pass (25 December 2026)

Worktree `../audit-machines`, branch `claude/audit-machines`. The owner: "check closely the machine app functional and ui and all
button. also the ui not close enough to docker desktop (i mean the option it offer) and feel empty". The first pass is in
[extras.md](extras.md).

## How it was tried
A real rootless Podman 5.4.2 with a storage, run folder, locks and settings of its own in `~/.cache/kite-audit-machines` (removed at the
end), its socket bound into the desk (`tests/desk/desk up … --bind DIR:WHERE`, new). Images: alpine, busybox, nginx:alpine,
redis:alpine. Containers: running, paused, stopped, with exit code 3, crash-looping, never started, with ports, volumes, limits, a health
check, a very long name, a compose project of three, 43 at once.

## Docker Desktop and Machines, page by page
Docker Desktop's side is from its manual (docs.docker.com/desktop, read on 25 December 2026). "Now" is this branch.

| Docker Desktop | Machines before | Now | Decision |
|---|---|---|---|
| **Quick search** over everything | no | Ctrl+K and Search in the side bar | built |
| **Engine at the foot**: state, CPU, memory, disk, version; pause, restart | no | the same; pause, resume, stop all; restart; free up space | built |
| Pause / **Resource saver** (its VM stops when idle) | not needed: Podman leaves after 5 s | the same | nothing to save: there is no VM |
| **Containers**: search | yes | yes | kept |
| … only running / stopped | All, Running | All, Running, Stopped | built |
| … columns, choose them, sort | no | image, ports, processor, memory, last started, ID; sorted by any; kept | built |
| … CPU and memory of each, totals, chart | one container's Stats tab only | in the list, together above it with their line | built |
| … ticks, bulk start/stop/restart/pause/delete | no | yes, six at a time, each line shows it | built |
| … port links | yes, also for databases | web ports only are links; "+2" for more | mended |
| … row menu: details, files, terminal, copy docker run, pause, restart, open in browser, image | part | all | built |
| … AI questions about a failing container | no | "Needs a look" on the Overview, with why and its log | without AI |
| **Compose app**: start, stop, pause, restart, delete, details | start, stop, restart, delete | all, with a page: logs of all as one, or of one; its file | built |
| **Logs**: search, copy, timestamps, clear, links, follow | search, copy, timestamps, clear, wrap | also links, save the whole log, "Go on following" | built |
| … regular expressions | no | no | not yet: plain search does for most |
| **Inspect** in readable groups and raw | raw JSON | both, with search and copy of each value | built |
| **Bind mounts** | yes | yes, with a way to the volume | kept |
| **Exec** (terminal) | yes | yes | mended: see below |
| **Docker Debug** (tools for images without a shell) | no | no | needs Docker's own images and account; Files works without a shell |
| **Files**: browse, marks, edit, save out, drag in, delete | mounts only | all; also stopped containers (deleting needs it to run) | built |
| **Stats** charts | yes, every 5 s | yes, every 2 s | mended |
| Limits, restart policy, rename, save as image, export (its CLI only) | rename | all | built |
| **Run** with name, ports, volumes, variables | also restart, command | also limits, network, user, folder, terminal, delete when stopped, read only | built |
| **Images**: size, created, in use, tags, filter, bulk delete with what it frees | list | all, sorted, untagged ones apart | built |
| … layers, history, info, used by | no | a page with the three | built |
| … run, pull, push, save, load, tag | run, pull, tag | all | built |
| … image under emulation (architecture chip) | no | its Info says the architecture | enough |
| … vulnerabilities (Scout), My Hub | no | no | need Docker's cloud and account |
| **Volumes**: size, in use, sort, filter, bulk delete | list | all | built |
| … stored data: look, save, edit, delete | open the folder | all | built |
| … clone, empty, export, import | no | all, with a file; containers wait meanwhile | built |
| … export to an image, a registry, a cloud; schedules | no | no | paid features there; a file does it |
| **Networks** (its CLI only) | no | list, create, delete, connect, disconnect | built: compose and databases need them |
| **Builds**: list, running ones, log, Dockerfile, error, arguments | no | all, for builds started here; stop, again, again with changes | built |
| … timing charts, traces, dependencies, import of records, cloud builders | no | no | need BuildKit, which Podman does not have |
| **Settings**: memory and CPU limits | no | what a new container may take | there is no VM to limit |
| … registry mirror (daemon.json), proxies | no | a mirror; proxies are KiteOS's | built |
| … sign in | no | in a terminal; sign out here | Machines sees no password |
| … start at sign-in, theme, terminal, updates, notifications | start at sign-in | the same | KiteOS has the others |
| **Clean up** with sizes | five kinds, no sizes | six kinds, each with its size | built |
| Kubernetes, extensions, Model Runner, Gordon, Offload, Scout, enhanced isolation | no | no | Docker's cloud, or a cluster nobody asked for |
| **First page**: examples | one (nginx) | six on the Overview and the empty Containers page | built |

## Broken before, mended
- **The terminal did not go to the engine the window shows**: `podman exec` looked in Podman's usual storage, whatever socket was used.
- **Every terminal that was closed left its shell running in the container** (both engines do so when their command goes): the shell has a mark
  now, and closing the terminal, the page or the window ends what carries it. Tried with `podman --url` and `docker`.
- **Limits**: see docs/MACHINES.md; the engine turns "no limit" into 1 % of a processor. Never shipped, found while building.
- What the engine said in `error` was shown as "The engine failed." (a push that is refused).
- An answer without a length (a command run in a container) could not be stopped and had no time limit.
- A container with several ports showed only one. A database's port was a link that no browser can open.
- "64 MB" was shown as 67 MB: memory is counted as computers do now.
- Stopping a project went one container after the other, ten seconds each; nothing showed that something was being done.
- Every change made the whole list anew. Lines stay now, with the keyboard, the ticks and the place.
- Stats came every 5 s, and only for one container.
- The Overview was read once: a container that started or stopped, or an engine that went away, was not seen until it was opened again.
- **A minimised window went on asking the engine**: Wayland never tells a window that it is minimised, and the app waited to be told. The page
  rests now after 10 s in which nothing was drawn, and the first frame wakes it (tried with Wayfire: both streams end, and come back).
- The first virtual machine's page only named two buttons; it has its ways to begin.

## Third pass: what a fresh reviewer found in 1.1.0 (17 faults, all mended)
Proved against a private Podman 5.4.2 unless it says otherwise; each has a test in tests/machines (test_files, test_pages, test_containers, test_engine, test_virt, test_power).
- **Deleting an image in use took its containers along**, running ones too (`force`). It is refused now, with their names; in a bulk delete they are left out and said. Nothing forces.
- Emptying, cloning, exporting or importing a volume stopped a `--rm` container, which deleted it. Refused before anything is stopped.
- A container that does not start again no longer costs the finished export (or the finished clone). One that does not stop: those stopped before it start again.
- The app's helper containers took a volume without a name along when they ended (Podman's AutoRemove), left new ones behind when made from an image with volumes, and are cleared when the app starts.
- A project's line spoke of the containers a search showed, and deleted all. It speaks of all, by name. Its tick, while it is closed, opens it and ticks them.
- Cancel said "Stopped" while the work went on. It waits until the work has ended; what cannot be stopped half done says so, and its end is told.
- Exports kept long and non-ASCII names under "volume/". Deleting a volume from its own page raced its helper.
- **Files: a folder of this computer or a volume put into the container** cannot be deleted from there, nor what has one below it; what is in it is said to be the person's own, with its path; a line over the list says whose folder it is.
- Images made here are not said to be "pulled again"; Docker is sent the login with a pull (test only); a bulk Restart starts nothing; a log is saved beside the old one first; logs of ended builds are read once.

**The same kinds, found while looking for more:**
- Podman leaves paused containers out of its list of what runs: one that uses a volume was not made to wait. It is now, and is paused again after.
- Podman refuses to stop a paused container: Stop resumes it first.
- Stopping a `--rm` container deletes it: the app asks first (Podman says which ones; for Docker nothing in its list does). **Battery saver stopped them too** and said they would start again: it leaves them alone.
- Cancel in the Run dialog while the container was being made: it was made, and nobody was told. It is taken away again, or said to run.
- A compose command that goes on after its window is closed says so, and how it ended.
- **Deleting a virtual machine deleted a disk another machine uses**, or that another machine's disk is made on top of. It stays, and is named; a disk outside Machines' folder is named before it goes; a disk that could not be deleted is said.
- Revert and delete of a suspended machine say that what it was doing is lost.

## Tried for real
Run with an example and with mistakes; compose up, stop, start, down; logs of a container that writes without pause (main loop held up 16 ms at
most); scrolling 43 containers (43 ms); bulk pause and delete of 32; rename, limits (checked in the cgroup), save as image, export, pause,
resume, kill, copy docker run; terminal; files looked at, changed, copied in, saved out, deleted, also with names with quotes, spaces and line ends; images pulled,
a wrong name, a pull cancelled, pushes refused by no registry and by Docker Hub, saved, loaded, deleted; volumes created, exported, imported, cloned,
emptied; networks created with wrong and right addresses, connected, disconnected, deleted; builds that end well, fail and are stopped; freeing up space; the engine
killed under the Containers page and the Overview. The Docker path (rounds of stats, `docker exec`) against Podman's Docker-like answers.
Virtual machines on libvirt's test driver: start, pause, resume, suspend, discard, snapshot, copy, delete, settings. Light and dark, 100 to 150 %,
360 x 400 to 1366 x 768, by keyboard.

## Not tried
- Docker Engine itself; a push that succeeds; signing in; a mirror that answers.
- "Restart the engine", starting containers at sign-in: the desk has no systemd.
- File choosers (stood in for), dropping files with the mouse, a real virtual machine and its screen.
- The progress of a large pull: the ones here were over in a second. Its words are tested with a fake engine.
- Health checks that fail: their timer needs systemd in the engine's run folder.

## Asked of the main session
- kite-machines needs a new version; `artwork/icons/symbols.py` has three more names (columns, network, build).
- The hover of a card's row (`kite-ui.css`) comes out darker than `kite_fill` says (#e2 on white); the theme's own hover seems to be added.

- Camera and Screenshot (`kite-camera`, `kite-screenshot-app`) also wait for ICONIFIED, which never comes on Wayland: read in the code, not tried.

## Proposals (the owner's taste)
- "Lately" could join lines such as "7 containers were deleted". (So since 2026.12.20.)
- A tray sign while containers run, as Docker's whale: it would need something that runs all the time, so it was left out.
- Regular expressions in the log's search.
