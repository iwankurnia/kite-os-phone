#!/bin/bash
# shellcheck disable=SC2016  # python snippets are passed as literal text
# Tests for KiteOS Machines (packages/kite-machines). Safe on any computer:
# the Python tests (tests/machines/run.py) point HOME, XDG_*, the runtime
# folder and the docker CLI's config into a scratch folder before anything is
# imported, and refuse real engines (KITE_MACHINES_NO_ENGINES): every engine
# they talk to is a fake on a socket in that folder, or libvirt's test driver.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
PKG=$REPO/packages/kite-machines
LIB=$PKG/usr/lib/kite/machines
pass=0; fail=0
ok()   { echo "  ok   $*"; pass=$((pass + 1)); }
bad()  { echo "  FAIL $*"; fail=$((fail + 1)); }
check() { local msg=$1; shift; if "$@"; then ok "$msg"; else bad "$msg"; fi; }

echo "== engine client, containers, compose, docker context, VM XML, snapshots, import, Battery saver"
# A screen that nobody sees, where there is one to be had (as tests/test-shell.sh): what needs one was
# passed over without a word.
run=(env -u WAYLAND_DISPLAY -u DISPLAY)
if command -v xvfb-run >/dev/null; then run+=(GDK_BACKEND=x11 xvfb-run -a -s "-screen 0 1366x768x24"); fi
if out=$("${run[@]}" python3 "$REPO/tests/machines/run.py" 2>&1); then
    ok "$(echo "$out" | tail -1)"
else
    echo "$out" | grep -v '^ok ' | tail -80
    bad "Python tests: $(echo "$out" | tail -1)"
fi

echo "== the package"
check "programs are executable and parse" bash -c "
    for f in '$LIB/kite-machines' '$LIB/kite-machines-power' '$LIB/kite-machines-save'; do
        [ -x \"\$f\" ] && python3 -m py_compile \"\$f\" || { echo \"\$f\"; exit 1; }
    done
    [ -x '$PKG/usr/bin/kite-machines' ] && sh -n '$PKG/usr/bin/kite-machines' && sh -n '$PKG/DEBIAN/postinst' && sh -n '$PKG/DEBIAN/prerm'
    for f in '$LIB'/kitemachines/*.py; do python3 -m py_compile \"\$f\" || exit 1; done"
find "$LIB" -name __pycache__ -prune -exec rm -rf {} +
check "the launcher file names the app id the window uses" bash -c \
    "grep -q '^StartupWMClass=org.kiteos.Machines$' '$PKG/usr/share/applications/org.kiteos.Machines.desktop' && \
     grep -q 'APP_ID = \"org.kiteos.Machines\"' '$LIB/kite-machines' && \
     grep -q '^Exec=kite-machines$' '$PKG/usr/share/applications/org.kiteos.Machines.desktop'"
if command -v desktop-file-validate >/dev/null; then
    check "desktop file is valid" desktop-file-validate "$PKG/usr/share/applications/org.kiteos.Machines.desktop"
fi
check "--help works without a screen" bash -c "env -u WAYLAND_DISPLAY -u DISPLAY python3 '$LIB/kite-machines' --help | grep -q 'kite-machines --console NAME'"
check "every page in the side bar has its module and class" python3 -c '
import ast, os, sys
lib = sys.argv[1]
src = open(os.path.join(lib, "kite-machines")).read()
pages = ast.literal_eval(src.split("PAGES = ", 1)[1].split("\n)\n", 1)[0] + "\n)")
for _id, _t, _i, module, cls in pages:
    tree = ast.parse(open(os.path.join(lib, "kitemachines", module + ".py")).read())
    assert cls in [n.name for n in tree.body if isinstance(n, ast.ClassDef)], (module, cls)
' "$LIB"
check "every kite-machines icon the code names is in the package (or the shell's theme)" bash -c '
    cd "'"$LIB"'"; missing=0
    for name in $(grep -oh "kite-machines-[a-z0-9-]*-symbolic" kite-machines kitemachines/*.py | sort -u); do
        [ -f "'"$PKG"'/usr/share/kite/machines/icons/$name.svg" ] || { echo "missing $name"; missing=1; }
    done; exit $missing'
check "icons are fill-only (GTK recolours fills, not strokes, in dark mode)" bash -c \
    "! grep -l 'stroke=' '$PKG'/usr/share/kite/machines/icons/*.svg"
check "the style sheets load in GTK" python3 -c '
import glob, sys, gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
for path in sorted(glob.glob(sys.argv[1] + "/*.css")):
    Gtk.CssProvider().load_from_path(path)' "$PKG/usr/share/kite/machines"
check "Podman's API is also where a rootless Docker's would be (Testcontainers looks only there), as a link made with the socket" bash -c \
    "f='$PKG/usr/lib/systemd/user/podman.socket.d/50-kite-machines.conf'; grep -v '^#' \"\$f\" | grep -v '^\$' | tr '\n' ' ' | grep -qx '\[Socket\] Symlinks=%t/docker.sock ' && \
     grep -q 'ln -s podman/podman.sock' '$PKG/DEBIAN/postinst'"
check "Depends names every engine part (KiteOS installs without Recommends)" bash -c "
    deps=\$(sed -n '/^Depends:/,/^[A-Z]/p' '$PKG/DEBIAN/control')
    for p in podman crun conmon fuse-overlayfs netavark nftables aardvark-dns passt uidmap catatonit docker-cli docker-compose \
             libvirt-daemon libvirt-daemon-driver-qemu python3-libvirt qemu-system-x86 qemu-utils qemu-system-modules-spice \
             ovmf swtpm virtiofsd gir1.2-spiceclientgtk-3.0 gir1.2-libosinfo-1.0 osinfo-db gir1.2-vte-2.91; do
        echo \"\$deps\" | grep -qE \"(^|[ ,])\$p(,|\$| )\" || { echo \"no \$p\"; exit 1; }
    done
    ! echo \"\$deps\" | grep -q 'libvirt-daemon-system'"
check "user units: passive sockets, libvirtd leaves when idle and suspends machines before the session ends" bash -c "
    u='$PKG/usr/lib/systemd/user'
    grep -q '^ListenStream=%t/libvirt/libvirt-sock$' \$u/kite-machines-libvirtd.socket &&
    grep -q '^FileDescriptorName=libvirtd.socket$' \$u/kite-machines-libvirtd.socket &&
    grep -q '^ExecStart=/usr/sbin/libvirtd --timeout 120 --config /usr/share/kite/machines/libvirtd.conf$' \$u/kite-machines-libvirtd.service &&
    grep -q '^LimitCORE=0:infinity$' \$u/kite-machines-libvirtd.service &&
    grep -qx 'keepalive_interval = -1' '$PKG/usr/share/kite/machines/libvirtd.conf' &&
    grep -q '^ExecStop=/usr/lib/kite/machines/kite-machines-save$' \$u/kite-machines-libvirtd.service &&
    grep -q '^PathChanged=/run/kite/power$' \$u/kite-machines-power.path &&
    grep -q '^Type=oneshot$' \$u/kite-machines-power.service"
if command -v systemd-analyze >/dev/null; then
    # needs a user service manager to talk to: none in a container (CI, the
    # rig), so there it is skipped rather than failed
    verify=$(cd "$PKG/usr/lib/systemd/user" && SYSTEMD_LOG_LEVEL=err systemd-analyze --user verify --man=no \
             kite-machines-*.service kite-machines-*.socket kite-machines-*.path 2>&1 || true)
    if echo "$verify" | grep -q 'Failed to initialize manager'; then
        echo "  skip user units verify (no user service manager here)"
    else
        check "user units verify" bash -c "! echo \"\$1\" | grep -v -e 'not executable' -e 'No such file' \
            -e 'Failed to prepare filename' | grep ." _ "$verify"
    fi
fi
check "short image names mean Docker Hub; rootless gets the cgroup controllers" bash -c \
    "grep -qx 'unqualified-search-registries = \[\"docker.io\"\]' '$PKG/etc/containers/registries.conf.d/50-kite-machines.conf' && \
     grep -qx 'Delegate=cpu cpuset io memory pids' '$PKG/usr/lib/systemd/system/user@.service.d/50-kite-machines.conf'"
check "postinst: subordinate ids, kvm group, both sockets for every account" bash -c "
    p='$PKG/DEBIAN/postinst'
    grep -q 'usermod --add-subuids' \$p && grep -q 'usermod --add-subgids' \$p &&
    grep -q 'adduser --quiet \"\$user\" kvm' \$p &&
    grep -q 'systemctl --global enable podman.socket kite-machines-libvirtd.socket' \$p"
check "opt-in: an extra in kite-update, App Centre and first-start setup, never on the ISO" bash -c \
    "grep -qE '^EXTRAS = \(.*\"kite-machines\"' '$REPO/packages/kite-system/usr/bin/kite-update' && \
     grep -qE '^EXTRAS = \(.*\"kite-machines\"' '$REPO/packages/kite-shell/usr/lib/kite/setup/kite-setup-apply' && \
     grep -q '(\"kite-machines\", \"Machines\",' '$REPO/packages/kite-storage/usr/bin/kite-app-centre' && \
     grep -q '\"kite-machines\": False' '$REPO/packages/kite-shell/usr/lib/kite/setup/kitesetup/pages.py' && \
     grep -q 'rm -f live/config/packages.chroot/kite-machines_\*.deb' '$REPO/build.sh'"
check "its app icon is in kite-shell's KiteOS theme (shown before it is installed)" bash -c \
    "grep -q 'app(\"kite-machines\"' '$REPO/artwork/icons/kite-icons.py' && \
     [ -f '$REPO/packages/kite-shell/usr/share/icons/KiteOS/scalable/apps/kite-machines.svg' ]"
# 2026-12-25: 16 timers, all one-shot (toasts, a refresh after a burst of events, one retry when the
# engine goes away, a dialog's delay, removing a closed view) except two: the VM thumbnails, every 5 s
# only while a machine runs and the page is shown, never in Battery saver; and the Builds page, every
# half second only while a build runs and the page is shown. A new one must be one-shot or justified here.
check "no polling: one-shot timers only, besides the VM thumbnails and a running build" bash -c "
    n=\$(grep -ho 'timeout_add[_a-z]*(' '$LIB/kite-machines' '$LIB'/kitemachines/*.py | wc -l)
    [ \"\$n\" -le 17 ] || { echo \"\$n timers\"; grep -n 'timeout_add' '$LIB/kite-machines' '$LIB'/kitemachines/*.py; exit 1; }"

echo
echo "machines tests: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
