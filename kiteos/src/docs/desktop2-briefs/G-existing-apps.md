# Work package G: the existing KiteOS apps on the new desktop

Container `kite2-g`, port 6090, screenshot prefix `g-`. Read `CLAUDE.md` and all
of `docs/DESKTOP2.md` first; its "Rules for an agent working on a package" bind
you.

KiteOS already has apps of its own from the XFCE days. XFCE and X11 are being
removed; kite-shell becomes the whole desktop package. These apps must work in
the Wayland session and look like the rest (the shared toolkit `kiteui`).

**How to change them.** The originals live in `packages/kite-desktop/`,
`packages/kite-storage/` and `packages/kite-system/`. For apps in
**kite-desktop** (which is going away), write the new version into
`packages/kite-shell/` at the SAME installed path (`usr/bin/kite-tasks` ...),
starting from a copy; leave the kite-desktop original untouched (the main
session deletes that package later). For apps in **kite-storage** and
**kite-system** (packages that stay), edit them in place, keeping every
command-line behaviour and every non-UI function exactly as it is, and keep
their existing tests in `tests/test-storage.sh` and `tests/test-system.sh`
passing (run those files' relevant checks in your container; do not edit the
test files except to add checks, and say what you added).

Your files: in `packages/kite-shell/`: `usr/bin/kite-tasks`,
`usr/share/applications/kite-tasks.desktop`,
`usr/share/polkit-1/actions/org.kiteos.tasks.policy` (carried over),
`usr/share/kite/apps/tasks.css`; in `packages/kite-storage/`: the App Centre
program and its launcher files (find them: `kite-app-centre`,
`kite-apps.desktop`, `kite-install-package.desktop`); in
`packages/kite-system/`: the `--window` part of `usr/sbin/kite-drivers` only;
plus `tests/shell/test_existing_*.py`.

**Use the shared toolkit**: `/usr/lib/kite/ui/kiteui.py` and
`/usr/share/kite/ui/kite-ui.css` (worktree: `packages/kite-shell/usr/lib/kite/ui/`,
`usr/share/kite/ui/`; read both, and look at how
`packages/kite-shell/usr/lib/kite/apps/kite-text` or the Settings app use
them). `kiteui.init(NAME)` with NAME equal to the launcher's file name so the
taskbar groups the window; `Icon=` the KiteOS theme's names (`kite-tasks`,
`kite-apps`, `kite-drivers`). An app in kite-storage or kite-system must still
start when `/usr/lib/kite/ui/kiteui.py` is missing (import guarded, plain GTK
fallback), because those packages do not depend on kite-shell.

1. **Task Manager** (`kite-tasks`, 1,426 lines, Python/GTK 3; docs/HANDOFF.md
   has three paragraphs on how it works and why: read them). It finds which
   processes have windows through X11 (`_NET_CLIENT_LIST`, `_NET_WM_PID` via
   ctypes libX11): replace that with the compositor's window list
   (`kite-wf call window-rules/list-views` gives each view's `pid`, `app-id`
   and `title`; or import `kiteshell/wf.py` from `/usr/lib/kite/shell`), with
   no X11 at all. `DESKTOP_SHELL` (the launcher processes it walks up to) must
   know the new desktop: `kite-shell`, `wayfire`, `kite-session`,
   `kite-autostart`, `swayidle`. The "KiteOS essentials" locked in the Startup
   tab change accordingly. Keep `kite-tasks --dump` and its tests on a fake
   /proc working. Restyle with kiteui: header bar with a centred pill group
   for Processes / Performance / Startup, pill buttons, cards, the compact
   720 x 500 window. Keep every behaviour the hand-off describes (grouping,
   memory = RssAnon, the network column and its "Not per app" row, disk per
   process, run as administrator through pkexec, drives appearing and
   disappearing).
2. **App Centre** (`kite-app-centre` in kite-storage): the same job: no X11,
   kiteui look (its pages as a centred pill group or a side bar, cards and
   rows, pills), behaviour unchanged, including the `.deb` handler
   (`--install-file`) and the external-disk choice. It must fit 1366 x 768.
3. **Drivers window** (`kite-drivers --window`): kiteui look; the same
   content also appears as a Settings page written by another agent, so keep
   this window small and consistent with it.
4. Anything else you find in those three packages that opens a window and
   would still be reachable on the new desktop (the installer's launcher
   `kite-install` is Calamares, a Qt app: leave it; `kite-power-settings` and
   `kite-login-settings` are replaced by Settings pages: leave them). List what
   you found and what you did with each.

Test each in the rig at 1366 x 768 with screenshots you look at: Task Manager
with several apps open (the groups must show the apps with windows, named and
with icons), each tab, End task on a test process; App Centre's pages and an
`--install-file` run with a small test .deb you build in the container; the
Drivers window. pytest for the GTK-free logic you touch (the window-list
adapter, the process grouping with the new launchers).

Report (up to 400 words): per app what you SAW working, what changed in
behaviour (should be nothing), what is not done or not verified, changes
needed in files you do not own.
