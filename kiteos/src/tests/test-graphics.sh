#!/bin/bash
# shellcheck disable=SC2016  # the tests match literal $... text
# Tests for graphics on computers with an NVIDIA chip or two graphics chips:
# which chip is the desktop's and which the dedicated one (kite-gpu), what an
# app is started with per driver and per power mode, the list of apps kept as
# marked copies of menu entries, NVIDIA's own driver as an option
# (kite-nvidia), what Settings > Graphics reads from the two, and kite-power's
# TLP drop-in that lets a second chip sleep plugged in too. Safe: works only
# inside a temp directory, with a made-up /sys and stand-ins for apt-get,
# apt-cache, apt-mark, dpkg-query, nvidia-detect, mokutil, update-initramfs,
# udevadm, notify-send, tlp and systemctl.
set -uo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok()   { echo "  ok   $*"; pass=$((pass + 1)); }
bad()  { echo "  FAIL $*"; fail=$((fail + 1)); }
check() { local msg=$1; shift; if "$@"; then ok "$msg"; else bad "$msg"; fi; }

KG=$REPO/packages/kite-shell/usr/bin/kite-gpu
KN=$REPO/packages/kite-shell/usr/lib/kite/kite-nvidia
KS=$REPO/packages/kite-shell/usr/lib/kite/shell/kitesettings/graphics.py   # Settings > Graphics (the page's data)
POLICY=$REPO/packages/kite-shell/usr/share/polkit-1/actions/org.kiteos.graphics.policy
PAGE=$REPO/packages/kite-shell/usr/lib/kite/shell/kitesettings/pages/graphics.py
LISTS=$REPO/live/config/package-lists
G=$T/g; mkdir -p "$G/bin" "$G/run" "$G/share/applications" "$G/home"
root() { [ "$(id -u)" = 0 ]; }
is() { [ "$1" = "$2" ]; }                       # is GOT WANTED
has() { grep -q -- "$2" <<<"$1"; }              # has TEXT PATTERN
hasnt() { ! grep -q -- "$2" <<<"$1"; }

# --- a made-up /sys ----------------------------------------------------------------------
fresh() { rm -rf "$G/sys"; mkdir -p "$G/sys/bus/pci/devices" "$G/sys/bus/pci/drivers"; }
# chip ADDRESS CLASS VENDOR DEVICE DRIVER BOOT STATUS [POWER STATE]   ("-": no driver, no boot_vga file)
chip() {
    local d=$G/sys/bus/pci/devices/$1
    mkdir -p "$d/power"
    echo "$2" > "$d/class"; echo "$3" > "$d/vendor"; echo "$4" > "$d/device"
    if [ "$5" != - ]; then mkdir -p "$G/sys/bus/pci/drivers/$5"; ln -s "$G/sys/bus/pci/drivers/$5" "$d/driver"; fi
    if [ "$6" != - ]; then echo "$6" > "$d/boot_vga"; fi
    echo "$7" > "$d/power/runtime_status"; echo "${8:-D0}" > "$d/power_state"; echo auto > "$d/power/control"
}
# part ADDRESS CLASS VENDOR : another function next to a chip (sound, USB, the processor's own devices)
part() { local d=$G/sys/bus/pci/devices/$1; mkdir -p "$d"; echo "$2" > "$d/class"; echo "$3" > "$d/vendor"; }
intel()      { chip 0000:00:02.0 0x030000 0x8086 0x46a6 "${1:-i915}" "${2:-1}" active; }
nvidia()     { chip 0000:01:00.0 "${3:-0x030200}" 0x10de 0x25a2 "${1:-nouveau}" "${2:--}" suspended D3cold; part 0000:01:00.1 0x040300 0x10de; }
amd_inside() { chip 0000:06:00.0 0x030000 0x1002 0x1638 amdgpu "${1:-1}" active; part 0000:06:00.1 0x040300 0x1002; part 0000:06:00.2 0x108000 0x1022; part 0000:06:00.3 0x0c0330 0x1022; }
amd_card()   { chip 0000:03:00.0 "${2:-0x038000}" 0x1002 0x73ff amdgpu "${1:--}" suspended D3cold; part 0000:03:00.1 0x040300 0x1002; }
mode() { if [ "$1" = - ]; then rm -f "$G/run/power"; else echo "$1" > "$G/run/power"; fi; }
gpu() { KITE_SYS="$G/sys" KITE_RUN="$G/run" XDG_DATA_HOME="$G/home" XDG_DATA_DIRS="$G/share" PATH="$G/bin:$PATH" python3 "$KG" "$@"; }
printf '#!/bin/sh\necho "notify-send $*" >> "%s/notices"\n' "$G" > "$G/bin/notify-send"
chmod 755 "$G/bin/notify-send"

echo "== kite-gpu: the chips"
mode ac
fresh; chip 0000:00:02.0 0x030000 0x8086 0x3185 i915 1 active
out=$(gpu)
check "the Chromebook (one Intel chip): one chip, integrated, the desktop's, no dedicated chip" bash -c \
    'grep -qx "Graphics chips: 1" <<<"$1" && grep -q "^Chip: Intel graphics (8086:3185) | integrated | i915 | awake | the desktop runs on it$" <<<"$1" && grep -q "^Dedicated chip: none" <<<"$1"' _ "$out"
check "one chip: nothing is added to an app's environment" is "$(gpu env)" ""
check "one chip: \"run\" simply runs the command, arguments intact" is "$(gpu run printf '%s|' "a b" c)" "a b|c|"

fresh; intel; nvidia nouveau
out=$(gpu)
check "Intel + NVIDIA (open driver): two chips, Intel the desktop's, NVIDIA dedicated and asleep (D3cold)" bash -c \
    'grep -qx "Graphics chips: 2" <<<"$1" && grep -q "^Chip: Intel .* | integrated | i915 | awake | the desktop runs on it$" <<<"$1" && grep -q "^Chip: NVIDIA graphics (10de:25a2) | dedicated | nouveau | asleep (D3cold) | not the desktop.s$" <<<"$1" && grep -q "^Dedicated chip: 0000:01:00.0, asleep (D3cold); listed apps start with DRI_PRIME=pci-0000_01_00_0$" <<<"$1"' _ "$out"
check "nouveau: an app is started with DRI_PRIME=<the chip's PCI path>, as switcheroo-control does" is "$(gpu env)" "DRI_PRIME=pci-0000_01_00_0"

fresh; intel; nvidia nvidia
check "NVIDIA's own driver: the three variables of PRIME render offload" is "$(gpu env | sort | tr '\n' ' ')" \
    "__GLX_VENDOR_LIBRARY_NAME=nvidia __NV_PRIME_RENDER_OFFLOAD=1 __VK_LAYER_NV_optimus=NVIDIA_only "
check "NVIDIA's own driver: no DRI_PRIME" hasnt "$(gpu env)" DRI_PRIME

fresh; amd_inside; nvidia nouveau
out=$(gpu)
check "AMD + NVIDIA: the AMD chip (next to the processor's own devices) is integrated, NVIDIA dedicated" bash -c \
    'grep -q "^Chip: AMD .* | integrated | amdgpu | awake | the desktop runs on it$" <<<"$1" && grep -q "^Dedicated chip: 0000:01:00.0" <<<"$1"' _ "$out"
check "AMD + NVIDIA: DRI_PRIME names the NVIDIA chip" is "$(gpu env)" "DRI_PRIME=pci-0000_01_00_0"

fresh; intel; amd_card
check "Intel + AMD: the AMD card (class \"other display\", no boot_vga) is dedicated: DRI_PRIME names it" is "$(gpu env)" "DRI_PRIME=pci-0000_03_00_0"
check "Intel + AMD: the card is shown asleep" has "$(gpu)" "^Chip: AMD graphics (1002:73ff) | dedicated | amdgpu | asleep (D3cold) | not the desktop.s$"

fresh; amd_inside; amd_card 0 0x030000
out=$(gpu)
check "AMD + AMD: the one the screen started on is integrated, the card (its companions carry the card's vendor) dedicated" bash -c \
    'grep -q "^Chip: AMD graphics (1002:1638) | integrated | amdgpu | awake | the desktop runs on it$" <<<"$1" && grep -q "^Chip: AMD graphics (1002:73ff) | dedicated | amdgpu | asleep" <<<"$1"' _ "$out"
check "AMD + AMD: DRI_PRIME names the card, not the chip in the processor" is "$(gpu env)" "DRI_PRIME=pci-0000_03_00_0"

fresh; chip 0000:00:01.0 0x030000 0x1002 0x9874 amdgpu 1 active; nvidia nouveau
check "an older AMD processor's chip (on bus 00) counts as integrated" has "$(gpu)" "^Chip: AMD graphics (1002:9874) | integrated "

fresh; intel i915 -; nvidia nouveau -
check "no boot_vga anywhere: the integrated chip is taken as the desktop's" has "$(gpu)" "^Chip: Intel .* | the desktop runs on it$"
check "no boot_vga anywhere: listed apps still go to the other chip" is "$(gpu env)" "DRI_PRIME=pci-0000_01_00_0"

fresh; intel i915 0; nvidia nvidia 1 0x030000
out=$(gpu)
check "a desktop computer with the monitor on the card: the card is the desktop's chip, nothing to choose" bash -c \
    'grep -q "^Chip: NVIDIA .* | dedicated | nvidia | .* | the desktop runs on it$" <<<"$1" && grep -q "^Dedicated chip: the screen is on it" <<<"$1"' _ "$out"
check "monitor on the card: apps are never sent to the weaker chip in the processor" is "$(gpu env)" ""

fresh; amd_inside 0; chip 0000:03:00.0 0x030000 0x1002 0x73ff amdgpu 1 active; part 0000:03:00.1 0x040300 0x1002
check "an AMD processor's chip beside an AMD card that drives the monitor: nothing is added" is "$(gpu env)" ""

fresh; intel; nvidia -
out=$(gpu)
check "the dedicated chip has no driver (NVIDIA's waits for its key): said so, and nothing is added" bash -c \
    'grep -q "^Dedicated chip: 0000:01:00.0, no driver$" <<<"$1" && [ -z "$2" ]' _ "$out" "$(gpu env)"

fresh; chip 0000:00:01.0 0x030000 0x1af4 0x1050 virtio-pci 1 active
check "a virtual machine's display: one chip of kind \"other\", nothing to choose" bash -c \
    'grep -q "| other | virtio-pci |" <<<"$1" && grep -q "^Dedicated chip: none" <<<"$1"' _ "$(gpu)"

fresh; intel; nvidia nvidia; echo active > "$G/sys/bus/pci/devices/0000:01:00.0/power/runtime_status"; echo on > "$G/sys/bus/pci/devices/0000:01:00.0/power/control"
check "a dedicated chip kept awake by its power control is pointed out" has "$(gpu)" '^Note: the dedicated chip may not go to sleep now'

echo "== kite-gpu: the power modes"
fresh; intel; nvidia nouveau
mode saving
check "Battery saver: listed apps stay on the integrated chip (nothing added)" is "$(gpu env)" ""
check "Battery saver: the read-out says so" has "$(gpu)" "^Power mode: Battery saver, listed apps stay on the integrated chip$"
check "Battery saver with --force: the dedicated chip after all" is "$(gpu env --force)" "DRI_PRIME=pci-0000_01_00_0"
for m in balanced ac full; do
    mode "$m"
    check "mode \"$m\": listed apps use the dedicated chip" is "$(gpu env)" "DRI_PRIME=pci-0000_01_00_0"
done
check "Balanced: the read-out says so" has "$(mode balanced; gpu)" "^Power mode: Balanced, listed apps use the dedicated chip$"
mode -
check "no mode written yet (early in the start): as plugged in" is "$(gpu env)" "DRI_PRIME=pci-0000_01_00_0"

echo "== kite-gpu run"
mode ac
check "run: the command gets the variable, and its arguments as they were" is \
    "$(gpu run sh -c 'echo "$DRI_PRIME|$1|$2"' _ "one two" three)" "pci-0000_01_00_0|one two|three"
check "run: a variable the person set by hand wins" is "$(DRI_PRIME=0 gpu run sh -c 'echo "$DRI_PRIME"')" "0"
fresh; intel; nvidia nvidia
check "run with NVIDIA's own driver: all three variables reach the command" is \
    "$(gpu run sh -c 'echo "$__NV_PRIME_RENDER_OFFLOAD $__GLX_VENDOR_LIBRARY_NAME $__VK_LAYER_NV_optimus ${DRI_PRIME:-unset}"')" "1 nvidia NVIDIA_only unset"
fresh; intel; nvidia nouveau
mode saving; rm -f "$G/notices"
check "run in Battery saver: the command runs on the integrated chip" is "$(DISPLAY=:0 gpu run sh -c 'echo "${DRI_PRIME:-unset}"')" "unset"
check "run in Battery saver: a notice says which app, and how to change it" bash -c \
    'grep -q "Battery saver: sh uses the integrated graphics chip" "$1" && grep -q "Balanced or Best performance" "$1"' _ "$G/notices"
rm -f "$G/notices"
check "run --force in Battery saver: the dedicated chip, no notice" bash -c \
    '[ "$1" = pci-0000_01_00_0 ] && [ ! -e "$2" ]' _ "$(DISPLAY=:0 gpu run --force sh -c 'echo "$DRI_PRIME"')" "$G/notices"
check "run in Battery saver without a desktop (a terminal over SSH): no notice is tried" bash -c \
    '[ "$1" = unset ] && [ ! -e "$2" ]' _ "$(env -u DISPLAY -u WAYLAND_DISPLAY bash -c "$(declare -f gpu); G='$G' KG='$KG'; gpu run sh -c 'echo \"\${DRI_PRIME:-unset}\"'")" "$G/notices"
mode ac; rm -f "$G/notices"
gpu run sh -c 'exit 0'
check "run outside Battery saver: no notice" test ! -e "$G/notices"
gpu run /nonexistent/program 2> "$G/err"; rc=$?
check "run: a command that does not exist ends with 127 and says which" bash -c '[ "$1" = 127 ] && grep -q "/nonexistent/program" "$2"' _ "$rc" "$G/err"
gpu run 2>/dev/null; rc=$?
check "run without a command is a usage error" is "$rc" 2
gpu run --force 2>/dev/null; rc=$?
check "run --force without a command is a usage error too" is "$rc" 2
gpu frobnicate 2>/dev/null; rc=$?
check "an unknown word is a usage error" is "$rc" 2
gpu run sh -c 'exit 7'; rc=$?
check "run passes the command's exit status on (it becomes the command: no process stays behind)" is "$rc" 7

echo "== kite-gpu apps: the list is marked copies of menu entries"
A=$G/share/applications; U=$G/home/applications
cat > "$A/game.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Great Game
Name[de]=Großes Spiel
Comment=Play; all day
Exec=/bin/true --fullscreen %U
Icon=game
DBusActivatable=true
PrefersNonDefaultGPU=true
Actions=new;editor;

[Desktop Action new]
Name=New game
Exec=/bin/true --new %f

[Desktop Action editor]
Name=Editor
Exec=env GAME_EDIT=1 /bin/true "--title=My Game" %F
DESKTOP
printf '[Desktop Entry]\nType=Application\nName=Plain\nExec=plain-app %%u\nTryExec=plain-app\n' > "$A/plain.desktop"
printf '[Desktop Entry]\nType=Link\nName=A link\nURL=https://example.org\n' > "$A/link.desktop"
printf '[Desktop Entry]\nType=Application\nName=Hidden one\nExec=hidden\nNoDisplay=true\nPrefersNonDefaultGPU=true\n' > "$A/hidden.desktop"
check "no list yet: said so, with how to add" has "$(gpu apps)" "^No apps are listed for the dedicated chip"
check "nobody is on the list by default: no menu entry of the person's is there before \"add\"" test ! -e "$U"
check "suggest: an app that asks for the dedicated chip itself is offered, a hidden one is not" bash -c \
    '[ "$1" = "Suggested: game.desktop | Great Game" ]' _ "$(gpu apps suggest)"
out=$(gpu apps add game.desktop); rc=$?
check "add: says what happens now, and that Battery saver is the exception" bash -c \
    '[ "$2" = 0 ] && grep -q "^Great Game now starts on the dedicated graphics chip (not in Battery saver)\.$" <<<"$1"' _ "$out" "$rc"
check "add: every Exec line is wrapped, field codes, quotes and \"env\" untouched" bash -c \
    '[ "$(grep -c "^Exec=" "$1")" = 3 ] && grep -qx "Exec=kite-gpu run /bin/true --fullscreen %U" "$1" && grep -qx "Exec=kite-gpu run /bin/true --new %f" "$1" && grep -qx "Exec=kite-gpu run env GAME_EDIT=1 /bin/true \"--title=My Game\" %F" "$1"' _ "$U/game.desktop"
check "add: the copy carries the marker, where it came from and a checksum of that" bash -c \
    'grep -qx "X-KiteOS-GPU=dedicated" "$1" && grep -qx "X-KiteOS-GPU-Source=$2/game.desktop" "$1" && grep -qE "^X-KiteOS-GPU-Source-Hash=[0-9a-f]{16}$" "$1" && head -1 "$1" | grep -q "^# Written by kite-gpu"' _ "$U/game.desktop" "$A"
check "add: the rest is the app's own entry (names in other languages, icon, actions, both groups)" bash -c \
    'grep -qx "Name\[de\]=Großes Spiel" "$1" && grep -qx "Icon=game" "$1" && grep -qx "Actions=new;editor;" "$1" && grep -qx "\[Desktop Action editor\]" "$1" && grep -qx "Comment=Play; all day" "$1"' _ "$U/game.desktop"
check "add: D-Bus activation is dropped (a launcher would start the app past the command)" bash -c '! grep -q "^DBusActivatable" "$1"' _ "$U/game.desktop"
check "add: TryExec names the program, so the entry leaves the menus with it" grep -qx "TryExec=/bin/true" "$U/game.desktop"
check "the markers sit in the [Desktop Entry] group, not in an action" bash -c \
    '[ "$(sed -n "/^\[Desktop Entry\]/,/^\[Desktop Action/p" "$1" | grep -c "^X-KiteOS-GPU")" = 3 ] && [ "$(grep -c "^X-KiteOS-GPU" "$1")" = 3 ]' _ "$U/game.desktop"
if python3 -c 'import gi; gi.require_version("Gio", "2.0")' 2>/dev/null; then
    # GLib takes an entry only if the first word of its command is a program
    # it can find: kite-gpu is in /usr/bin on KiteOS, in a folder of ours here
    mkdir -p "$G/path"; printf '#!/bin/sh\nexec python3 "%s" "$@"\n' "$KG" > "$G/path/kite-gpu"; chmod 755 "$G/path/kite-gpu"
    check "GLib (what KiteOS Start uses) reads the copy: the person's entry wins, with the wrapped command" bash -c \
        'PATH="$1/path:$PATH" XDG_DATA_HOME="$1/home" XDG_DATA_DIRS="$1/share" python3 - <<PY
from gi.repository import Gio
info = Gio.DesktopAppInfo.new("game.desktop")
assert info.get_filename().startswith("$1/home/"), info.get_filename()
assert info.get_commandline() == "kite-gpu run /bin/true --fullscreen %U", info.get_commandline()
assert info.list_actions() == ["new", "editor"], info.list_actions()
assert info.get_boolean("DBusActivatable") is False
PY' _ "$G"
    # (a search path with nothing in it: on a KiteOS system, or a test rig
    # that has the packages, kite-gpu really is in /usr/bin)
    mkdir -p "$G/nopath"
    check "without kite-gpu on the computer GLib falls back to the app's own entry (the app still starts)" bash -c \
        'PATH="$1/nopath" XDG_DATA_HOME="$1/home" XDG_DATA_DIRS="$1/share" "$2" -c "
from gi.repository import Gio
assert Gio.DesktopAppInfo.new(\"game.desktop\").get_filename().startswith(\"$1/share/\")"' _ "$G" "$(command -v python3)"
    sed "s|^TryExec=/bin/true|TryExec=/nonexistent/game|" "$U/game.desktop" > "$G/home/applications/gone-game.desktop"
    check "an entry whose program is gone (TryExec) is no entry for GLib: it leaves the menus" bash -c \
        'PATH="$1/path:$PATH" XDG_DATA_HOME="$1/home" XDG_DATA_DIRS="$1/share" python3 -c "
from gi.repository import Gio
try:
    info = Gio.DesktopAppInfo.new(\"gone-game.desktop\")
except TypeError:
    info = None
assert info is None, info"' _ "$G"
    rm -f "$G/home/applications/gone-game.desktop"
else
    echo "  (skipped: python3-gi is not here)"
fi
cp "$U/game.desktop" "$G/first"
gpu apps add game >/dev/null
check "add again (and without \".desktop\"): the same file, nothing wrapped twice" cmp -s "$G/first" "$U/game.desktop"
check "the list names the app" is "$(gpu apps)" "App: game.desktop | Great Game"
check "the read-out counts and names the list" bash -c 'grep -qx "Apps for the dedicated chip: 1" <<<"$1" && grep -qx "App: game.desktop | Great Game" <<<"$1"' _ "$(gpu)"
check "suggest no longer offers what is on the list" is "$(gpu apps suggest)" ""
gpu apps add plain.desktop >/dev/null
check "an entry with its own TryExec keeps it (one TryExec line)" bash -c '[ "$(grep -c "^TryExec=" "$1")" = 1 ] && grep -qx "TryExec=plain-app" "$1" && grep -qx "Exec=kite-gpu run plain-app %u" "$1"' _ "$U/plain.desktop"
out=$(gpu apps add link.desktop); rc=$?
check "an entry without a command (a link) is refused and nothing is written" bash -c '[ "$2" = 1 ] && grep -q "has no command" <<<"$1" && [ ! -e "$3" ]' _ "$out" "$rc" "$U/link.desktop"
out=$(gpu apps add nothere.desktop); rc=$?
check "an app that is not installed is refused" bash -c '[ "$2" = 1 ] && grep -q "No app with the menu entry nothere.desktop is installed" <<<"$1"' _ "$out" "$rc"
for word in ../etc/passwd /etc/passwd "a b" ""; do
    gpu apps add "$word" >/dev/null 2>&1; rc=$?
    check "a name that is not a plain menu entry (\"$word\") is refused" is "$rc" 2
done
check "refusals wrote nothing outside the person's applications folder" bash -c '[ "$(find "$1/home" -type f | sort | tr "\n" " ")" = "$1/home/applications/game.desktop $1/home/applications/plain.desktop " ]' _ "$G"

# the app is updated: its entry changes
sed -i 's|^Exec=/bin/true --fullscreen %U|Exec=/bin/true --windowed %U|' "$A/game.desktop"
check "the app's own entry changed: the list says so" has "$(gpu apps)" "^App: game.desktop | Great Game | changed$"
out=$(gpu apps refresh)
check "refresh renews the copy from the new entry" bash -c 'grep -q "Great Game: renewed" <<<"$1" && grep -qx "Exec=kite-gpu run /bin/true --windowed %U" "$2"' _ "$out" "$U/game.desktop"
check "after refresh nothing is \"changed\"" hasnt "$(gpu apps)" "changed"
rm "$A/plain.desktop"
check "the app was removed from the computer: the list says \"gone\"" has "$(gpu apps)" "^App: plain.desktop | Plain | gone$"
out=$(gpu apps refresh)
check "refresh takes a gone app's copy away (no dead entry stays in the menus)" bash -c 'grep -q "Plain: taken off the list" <<<"$1" && [ ! -e "$2" ]' _ "$out" "$U/plain.desktop"

out=$(gpu apps remove game.desktop); rc=$?
check "remove: the copy is deleted and the app is back on the integrated chip" bash -c '[ "$2" = 0 ] && [ ! -e "$3" ] && grep -q "starts on the integrated chip again" <<<"$1"' _ "$out" "$rc" "$U/game.desktop"
out=$(gpu apps remove game.desktop); rc=$?
check "remove what is not on the list: refused" bash -c '[ "$2" = 1 ] && grep -q "is not on the list" <<<"$1"' _ "$out" "$rc"

# the person has an entry of their own for the app (a menu editor made it)
printf '[Desktop Entry]\nType=Application\nName=My Game\nExec=/bin/true --mine %%U\nIcon=mine\n' > "$U/game.desktop"
cp "$U/game.desktop" "$G/mine"
out=$(gpu apps remove game.desktop); rc=$?
check "remove never deletes an entry kite-gpu did not write" bash -c '[ "$1" = 1 ] && cmp -s "$2" "$3"' _ "$rc" "$G/mine" "$U/game.desktop"
check "an entry of the person's own is not on the list" hasnt "$(gpu apps)" "game.desktop"
gpu apps add game.desktop >/dev/null
check "add over the person's own entry: theirs is wrapped (not the system's), and kept aside" bash -c \
    'grep -qx "Exec=kite-gpu run /bin/true --mine %U" "$1" && grep -qx "Name=My Game" "$1" && grep -qx "X-KiteOS-GPU=dedicated" "$1" && cmp -s "$2" "$3/home/kite/gpu/game.desktop"' _ "$U/game.desktop" "$G/mine" "$G"
gpu apps add game.desktop >/dev/null
check "add again keeps the person's entry as the source (the kept copy is not overwritten by ours)" cmp -s "$G/mine" "$G/home/kite/gpu/game.desktop"
check "nothing is \"changed\" or \"gone\" for it" is "$(gpu apps)" "App: game.desktop | My Game"
gpu apps remove game.desktop >/dev/null
check "remove puts the person's own entry back, byte for byte, and keeps nothing aside" bash -c 'cmp -s "$1" "$2" && [ ! -e "$3/home/kite/gpu/game.desktop" ]' _ "$G/mine" "$U/game.desktop" "$G"
rm -f "$U/game.desktop"

echo "== kite-nvidia: NVIDIA's own driver, on request"
N=$T/n; mkdir -p "$N/bin" "$N/proc"
KERNEL=6.12.118+deb13-amd64
cat > "$N/bin/dpkg-query" <<EOF
#!/bin/sh
case "\$*" in *'\${Version}'*) printf '550.163.01-2'; exit 0 ;; esac
while IFS='	' read -r p s; do printf '%s\t%s\tii \n' "\$p" "\${s:-\$p}"; done < "$N/installed"
EOF
cat > "$N/bin/apt-get" <<EOF
#!/bin/sh
echo "apt-get \$*" >> "$N/calls"
drop() { grep -v "^\$1	" "$N/installed" > "$N/installed.new"; mv "$N/installed.new" "$N/installed"; }
put() { grep -q "^\$1	" "$N/installed" || printf '%s\t%s\n' "\$1" "\${2:-\$1}" >> "$N/installed"; }
case "\$1" in
    indextargets) cat "$N/targets" ;;
    update) [ ! -e "$N/offline" ] || exit 100 ;;
    install)
        for p in "\$@"; do
            case "\$p" in
                -*|install) ;;
                nvidia-detect) put nvidia-detect nvidia-graphics-drivers ;;
                nvidia-driver)
                    [ -e "$N/apt-fails" ] && exit 100
                    for d in nvidia-driver nvidia-kernel-dkms nvidia-kernel-support nvidia-alternative firmware-nvidia-gsp xserver-xorg-video-nvidia libnvidia-glcore; do put \$d nvidia-graphics-drivers; done
                    put nvidia-modprobe; put nvidia-support; put nvidia-kernel-common nvidia-support; put nvidia-installer-cleanup nvidia-support
                    put glx-alternative-nvidia glx-alternatives; put glx-diversions glx-alternatives; put update-glx glx-alternatives
                    put dkms; put patch; put gcc-14; put cpp-14 gcc-14; put linux-kbuild-6.12.118+deb13 linux
                    if [ ! -e "$N/no-build" ]; then
                        mkdir -p "$N/root/lib/modules/\$(cat "$N/built-for")/updates/dkms" "$N/root/var/lib/dkms"
                        : > "$N/root/lib/modules/\$(cat "$N/built-for")/updates/dkms/nvidia-current.ko.xz"
                        : > "$N/root/var/lib/dkms/mok.pub"
                    fi ;;
                nvidia-vulkan-icd) put nvidia-vulkan-icd nvidia-graphics-drivers ;;
                linux-headers-*) put "\$p" linux ;;
                *) put "\$p" ;;
            esac
        done ;;
    purge)
        for p in "\$@"; do case "\$p" in -*|purge) ;; *) drop "\$p" ;; esac; done
        grep -q "^nvidia-kernel-dkms	" "$N/installed" || rm -rf "$N/root/lib/modules"
        ;;
    -s)
        shift; recommends=important
        while [ "\$1" = -o ]; do [ "\$2" != APT::AutoRemove::RecommendsImportant=false ] || recommends=no; shift 2; done
        case "\$1" in
            # "PACKAGE [HOLDER [r]]": nothing needs PACKAGE once HOLDER is gone
            # ("r": HOLDER only recommends it, which holds it only while apt
            # counts recommends); like the real one, a kernel's headers are never offered
            autoremove) while read -r p holder why; do
                    if grep -q "^\$p	" "$N/installed" && { [ -z "\$holder" ] || ! grep -q "^\$holder	" "$N/installed" || { [ "\$why" = r ] && [ \$recommends = no ]; }; }; then echo "Remv \$p [1.0]"; fi
                done < "$N/orphans" ;;
            purge) shift; for p in "\$@"; do echo "Purg \$p [1.0]"; done
                if [ -e "$N/needs-headers" ]; then echo "Purg \$(cat "$N/needs-headers") [1.0]"; fi ;;
        esac ;;
esac
exit 0
EOF
printf '#!/bin/sh\ngrep -qx "$3" "%s/available" || { echo "E: No packages found"; exit 100; }\n' "$N" > "$N/bin/apt-cache"
printf '#!/bin/sh\necho "apt-mark $*" >> "%s/calls"\nif [ "$1" = showmanual ]; then cat "%s/manual"; fi\n' "$N" "$N" > "$N/bin/apt-mark"
printf '#!/bin/sh\necho "nvidia-detect $*" >> "%s/calls"\ncat "%s/detect"\n' "$N" "$N" > "$N/bin/nvidia-detect"
cat > "$N/bin/mokutil" <<EOF
#!/bin/sh
echo "mokutil \$*" >> "$N/calls"
case "\$1" in
    --test-key) cat "$N/keystate" ;;
    --import) cat > "$N/mok-typed"; [ ! -e "$N/mok-fails" ] ;;
esac
EOF
printf '#!/bin/sh\necho "update-initramfs $*" >> "%s/calls"\n' "$N" > "$N/bin/update-initramfs"
printf '#!/bin/sh\necho "udevadm $*" >> "%s/calls"\n' "$N" > "$N/bin/udevadm"
chmod 755 "$N"/bin/*
SUPPORTED='Checking driver support for PCI ID [10de:25a2]
Your card is supported by all driver versions.
Your card is also supported by the Tesla 535 drivers series.
It is recommended to install the
    nvidia-driver
package.'
TOO_OLD='Checking driver support for PCI ID [10de:0fc6]
Your card is only supported by the Tesla 470 drivers series, which is only available up to bookworm.'
ALL_SECTIONS='http://deb.debian.org/debian/|trixie|main|Packages
http://deb.debian.org/debian/|trixie|contrib|Packages
http://deb.debian.org/debian/|trixie|non-free|Packages
http://deb.debian.org/debian/|trixie|non-free-firmware|Packages
http://deb.debian.org/debian/|trixie|main|Translations
http://deb.debian.org/debian/|trixie-updates|main|Packages
http://security.debian.org/debian-security/|trixie-security|main|Packages'
MAIN_ONLY='http://deb.debian.org/debian/|trixie|main|Packages
http://deb.debian.org/debian/|trixie|non-free-firmware|Packages
http://deb.debian.org/debian/|trixie-updates|main|Packages
http://security.debian.org/debian-security/|trixie-security|main|Packages'
# computer [two|one|none] : an installed KiteOS as it comes, with or without an NVIDIA chip
computer() {
    rm -rf "$N/root" "$N/calls" "$N/offline" "$N/apt-fails" "$N/no-build" "$N/mok-typed" "$N/mok-fails" "$N/needs-headers"
    mkdir -p "$N/root"
    fresh
    case "${1:-two}" in
        two) intel; nvidia nouveau ;;
        one) chip 0000:01:00.0 0x030000 0x10de 0x25a2 nouveau 1 active ;;
        none) intel ;;
    esac
    echo "BOOT_IMAGE=/vmlinuz root=UUID=1 quiet splash" > "$N/proc/cmdline"
    printf '%s\n' "linux-image-amd64	linux-signed-amd64" "linux-image-$KERNEL	linux-signed-amd64" "firmware-nvidia-graphics	firmware-nonfree" "xserver-xorg-core	xorg-server" "mokutil	mokutil" "git	git" > "$N/installed"
    printf '%s\n' nvidia-detect nvidia-driver nvidia-vulkan-icd "linux-headers-$KERNEL" linux-headers-amd64 > "$N/available"
    printf '%s\n' "$ALL_SECTIONS" > "$N/targets"
    printf '%s\n' "$SUPPORTED" > "$N/detect"
    printf '%s\n' dkms linux-headers-amd64 glx-diversions update-glx "gcc-14 linux-headers-$KERNEL" "cpp-14 linux-headers-$KERNEL" \
        "linux-kbuild-6.12.118+deb13 linux-headers-$KERNEL" "patch git r" > "$N/orphans"
    printf '%s\n' linux-image-amd64 mokutil git > "$N/manual"
    echo "$KERNEL" > "$N/built-for"
    echo "/var/lib/dkms/mok.pub is not enrolled" > "$N/keystate"
}
kn() { KITE_SYS="$G/sys" KITE_PROC="$N/proc" KITE_ROOT="$N/root" KITE_KERNEL="$KERNEL" PATH="$N/bin:$PATH" python3 "$KN" "$@"; }
calls() { cat "$N/calls" 2>/dev/null; }
pkg() { grep -q "^$1	" "$N/installed"; }
secure_boot() { mkdir -p "$G/sys/kernel/security"; echo "none [integrity] confidentiality" > "$G/sys/kernel/security/lockdown"; }

computer none
check "no NVIDIA chip: the read-out says so and nothing more" is "$(kn)" "NVIDIA chip: none"
computer two
out=$(kn); printf '%s\n' "$out" > "$G/nv-open.txt"
check "an NVIDIA chip on the open driver: chip, second chip, driver in use, not installed, Secure Boot, no restart" bash -c \
    'grep -qx "NVIDIA chip: 10de:25a2 at 0000:01:00.0" <<<"$1" && grep -qx "Second graphics chip: yes" <<<"$1" && grep -qx "Driver in use: nouveau (the open driver)" <<<"$1" && grep -qx "NVIDIA.s own driver: not installed" <<<"$1" && grep -qx "Secure Boot: off" <<<"$1" && grep -qx "Restart needed: no" <<<"$1"' _ "$out"
check "reading costs nothing: no apt, no password tool" test ! -e "$N/calls"
kn frobnicate 2>/dev/null; rc=$?
check "an unknown word is a usage error" is "$rc" 2
kn install extra 2>/dev/null; rc=$?
check "\"install\" takes no further words" is "$rc" 2

if root; then
    if command -v runuser >/dev/null && runuser -u nobody -- python3 -c 'import sys; open(sys.argv[1])' "$KN" 2>/dev/null; then
        out=$(runuser -u nobody -- env KITE_SYS="$G/sys" python3 "$KN" install 2>&1); rc=$?
        check "install as an ordinary user is refused, with what to run" bash -c '[ "$2" = 1 ] && grep -q "run it as root" <<<"$1"' _ "$out" "$rc"
    else
        echo "  (skipped: no way to run as another user here)"
    fi

    computer none
    out=$(kn install); rc=$?
    check "install without an NVIDIA chip: refused, apt never called" bash -c '[ "$2" = 1 ] && grep -q "no NVIDIA graphics chip" <<<"$1" && [ ! -e "$3" ]' _ "$out" "$rc" "$N/calls"

    computer two; echo "BOOT_IMAGE=/live/vmlinuz boot=live components quiet" > "$N/proc/cmdline"
    out=$(kn install); rc=$?
    check "install in the live session (the stick): refused, apt never called" bash -c '[ "$2" = 1 ] && grep -q "Install KiteOS on the computer first" <<<"$1" && [ ! -e "$3" ]' _ "$out" "$rc" "$N/calls"
    check "the read-out names the live session" has "$(kn)" "^Live session: yes$"

    computer two; : > "$N/offline"
    out=$(kn install); rc=$?
    check "install offline: stops at the package lists, nothing installed" bash -c '[ "$2" = 1 ] && grep -q "Is the computer online" <<<"$1" && ! grep -q "apt-get install" "$3"' _ "$out" "$rc" "$N/calls"

    computer two
    out=$(kn install < /dev/null); rc=$?
    check "install on a KiteOS with two chips: done, and a restart is asked for" bash -c \
        '[ "$2" = 0 ] && grep -q "^NVIDIA.s driver is installed (nvidia-driver)\.$" <<<"$1" && grep -q "^Restart the computer to start using it\.$" <<<"$1"' _ "$out" "$rc"
    check "Debian's sections were already read (KiteOS has them): no file of its own is added" test ! -e "$N/root/etc/apt/sources.list.d/kite-nvidia.sources"
    check "Debian's own tool is asked about this chip's PCI ID" bash -c 'grep -qx "nvidia-detect 10de:25a2" "$1"' _ "$N/calls"
    check "one install: the driver Debian named, Vulkan, the headers of this kernel and of those to come; no Recommends" bash -c \
        'grep -qx "apt-get install -y --no-install-recommends nvidia-driver nvidia-vulkan-icd linux-headers-$2 linux-headers-amd64" "$1" && [ "$(grep -c "^apt-get install" "$1")" = 2 ]' _ "$N/calls" "$KERNEL"
    check "two chips: the driver is told to switch the NVIDIA chip off when idle (Debian's module name)" bash -c \
        'grep -qx "options nvidia-current NVreg_DynamicPowerManagement=0x02" "$1/etc/modprobe.d/kite-nvidia.conf"' _ "$N/root"
    check "two chips: NVIDIA's udev rules (the chip may sleep when its driver binds; its sound and USB-C too)" bash -c \
        'f="$1/etc/udev/rules.d/80-kite-nvidia-pm.rules"; [ "$(grep -c "ATTR{vendor}==\"0x10de\"" "$f")" = 7 ] && grep -q "ACTION==\"bind\".*ATTR{class}==\"0x030200\".*ATTR{power/control}=\"auto\"" "$f" && grep -q "ATTR{class}==\"0x040300\".*=\"auto\"" "$f" && grep -q "udevadm control --reload" "$2"' _ "$N/root" "$N/calls"
    check "what the install brought is noted, with what was asked for by name" bash -c \
        'f="$1/var/lib/kite/nvidia-packages"; grep -qx "nvidia-driver asked" "$f" && grep -qx "linux-headers-amd64 asked" "$f" && grep -qx "nvidia-detect asked" "$f" && grep -qx "gcc-14" "$f" && grep -qx "dkms" "$f" && ! grep -q "^linux-image\|^firmware-nvidia-graphics\|^mokutil" "$f"' _ "$N/root"
    check "Secure Boot off: the firmware is not asked anything" bash -c '! grep -q "mokutil --import" "$1"' _ "$N/calls"
    out=$(kn); printf '%s\n' "$out" > "$G/nv-installed.txt"     # read by the window's checks below
    check "afterwards: installed, built for this kernel, a restart needed (the open driver still runs)" bash -c \
        'grep -qx "NVIDIA.s own driver: installed (nvidia-driver 550.163.01-2)" <<<"$1" && grep -qx "Kernel module: built for this kernel" <<<"$1" && grep -qx "Restart needed: yes" <<<"$1" && grep -qx "Driver in use: nouveau (the open driver)" <<<"$1"' _ "$out"

    # after the restart NVIDIA's driver runs
    rm "$G/sys/bus/pci/devices/0000:01:00.0/driver"; mkdir -p "$G/sys/bus/pci/drivers/nvidia" "$G/sys/module/nvidia"
    ln -s "$G/sys/bus/pci/drivers/nvidia" "$G/sys/bus/pci/devices/0000:01:00.0/driver"; echo 550.163.01 > "$G/sys/module/nvidia/version"
    kn > "$G/nv-running.txt"
    check "after the restart: NVIDIA's own driver in use, no restart needed" bash -c \
        'grep -qx "Driver in use: nvidia 550.163.01 (NVIDIA.s own)" <<<"$1" && grep -qx "Restart needed: no" <<<"$1"' _ "$(kn)"

    # removal, with something the owner asked apt for since
    echo gcc-14 >> "$N/manual"; : > "$N/calls"
    out=$(kn remove); rc=$?
    check "remove: back to the open driver after a restart" bash -c '[ "$2" = 0 ] && grep -q "Restart the computer: the open driver takes over again" <<<"$1"' _ "$out" "$rc"
    check "remove: NVIDIA's packages go (driver, module source, firmware for it, helpers, the nouveau blacklist's package)" bash -c \
        '! grep -qE "^(nvidia-|firmware-nvidia-gsp|xserver-xorg-video-nvidia|libnvidia|glx-alternative-nvidia)" "$1"' _ "$N/installed"
    check "remove: the open driver's firmware stays" pkg firmware-nvidia-graphics
    check "remove: what came with it and nothing needs goes too: DKMS, the kernel's headers (apt never offers those: by name), then the build tools they held, and patch, which git only recommends" bash -c \
        '! grep -qE "^(dkms|patch|cpp-14|linux-headers-|linux-kbuild-|glx-diversions|update-glx)" "$1"' _ "$N/installed"
    check "remove: a package the owner has since asked apt for by name (gcc-14) stays" pkg gcc-14
    check "remove: the kernel and everything from before are untouched (git too, which recommends patch)" bash -c 'grep -q "^git	" "$1" && grep -q "^linux-image-amd64	" "$1" && grep -q "^xserver-xorg-core	" "$1" && grep -q "^mokutil	" "$1"' _ "$N/installed"
    check "remove: only named packages are purged, never a pattern or a bare autoremove" bash -c \
        '! grep -qE "^apt-get (purge|remove|autoremove).*[*^]" "$1" && ! grep -qx "apt-get autoremove.*" "$1" && grep -qx "apt-get -s -o APT::AutoRemove::RecommendsImportant=false autoremove" "$1"' _ "$N/calls"
    check "remove: its own files are gone (driver option, udev rules, the note)" bash -c \
        '[ ! -e "$1/etc/modprobe.d/kite-nvidia.conf" ] && [ ! -e "$1/etc/udev/rules.d/80-kite-nvidia-pm.rules" ] && [ ! -e "$1/var/lib/kite/nvidia-packages" ]' _ "$N/root"
    check "remove: the start-up files are rebuilt, so the open driver loads again" grep -qx "update-initramfs -u" "$N/calls"
    kn > "$G/nv-removed.txt"
    check "after removing, before the restart: a restart is needed" has "$(cat "$G/nv-removed.txt")" "^Restart needed: yes$"
    : > "$N/calls"
    out=$(kn remove); rc=$?
    check "remove again: nothing to do, nothing run" bash -c '[ "$2" = 0 ] && grep -q "is not installed. Nothing was changed" <<<"$1" && [ ! -s "$3" ]' _ "$out" "$rc" "$N/calls"

    computer two
    kn install < /dev/null > /dev/null
    printf 'other-dkms-thing\tother\n' >> "$N/installed"; echo other-dkms-thing > "$N/needs-headers"
    kn remove > /dev/null
    check "remove where something else has come to need the kernel's headers: they stay, with the tools they hold; the driver still goes" bash -c \
        'grep -q "^linux-headers-$2	" "$1" && grep -q "^gcc-14	" "$1" && grep -q "^other-dkms-thing	" "$1" && ! grep -q "^nvidia\|^dkms	" "$1"' _ "$N/installed" "$KERNEL"

    computer one
    kn install < /dev/null > /dev/null
    check "one chip (a desktop computer's card): no power-down option, no udev rules" bash -c \
        '[ ! -e "$1/etc/modprobe.d/kite-nvidia.conf" ] && [ ! -e "$1/etc/udev/rules.d/80-kite-nvidia-pm.rules" ] && grep -q "^nvidia-driver	" "$2"' _ "$N/root" "$N/installed"

    computer two; printf '%s\n' "$MAIN_ONLY" > "$N/targets"
    out=$(kn install < /dev/null); rc=$?
    check "a system that reads Debian's main section only: contrib and non-free are added in a file of its own" bash -c \
        'f="$1/etc/apt/sources.list.d/kite-nvidia.sources"; [ "$2" = 0 ] && grep -qx "Types: deb" "$f" && grep -qx "URIs: http://deb.debian.org/debian/" "$f" && grep -qx "Suites: trixie trixie-updates" "$f" && grep -qx "Components: contrib non-free" "$f"' _ "$N/root" "$rc"
    check "the window's log says which sections were added" has "$out" "Debian.s contrib, non-free sections are now read too"
    kn remove > /dev/null
    check "remove takes that file away again" test ! -e "$N/root/etc/apt/sources.list.d/kite-nvidia.sources"

    computer two; : > "$N/targets"
    out=$(kn install < /dev/null); rc=$?
    check "where Debian's packages come from cannot be told: nothing installed" bash -c '[ "$2" = 1 ] && grep -q "Could not tell where" <<<"$1" && ! grep -q "apt-get install" "$3"' _ "$out" "$rc" "$N/calls"

    computer two; printf '%s\n' "$MAIN_ONLY" > "$N/targets"; printf '%s\n' "$TOO_OLD" > "$N/detect"
    out=$(kn install < /dev/null); rc=$?
    check "a chip Debian 13 has no driver for: said in Debian's words, the open driver stays" bash -c \
        '[ "$2" = 1 ] && grep -q "Debian 13 has no NVIDIA driver for this chip" <<<"$1" && grep -q "only supported by the Tesla 470 drivers series" <<<"$1"' _ "$out" "$rc"
    check "... and nothing is left behind: no driver, no detection tool, no extra sections, no note" bash -c \
        '! grep -q "^nvidia" "$1" && [ ! -e "$2/etc/apt/sources.list.d/kite-nvidia.sources" ] && [ ! -e "$2/var/lib/kite/nvidia-packages" ] && ! grep -q "apt-get install.*nvidia-driver" "$3"' _ "$N/installed" "$N/root" "$N/calls"

    computer two; : > "$N/no-build"
    out=$(kn install < /dev/null); rc=$?
    check "the driver cannot be built for this kernel: taken off again, the open driver stays" bash -c \
        '[ "$2" = 1 ] && grep -q "Taking it off again" <<<"$1" && ! grep -q "^nvidia\|^dkms" "$3" && [ ! -e "$4/etc/modprobe.d/kite-nvidia.conf" ] && grep -q "^firmware-nvidia-graphics	" "$3"' _ "$out" "$rc" "$N/installed" "$N/root"

    computer two; : > "$N/apt-fails"
    out=$(kn install < /dev/null); rc=$?
    check "apt fails half-way: the same clean-up" bash -c '[ "$2" = 1 ] && grep -q "Taking it off again" <<<"$1" && ! grep -q "^nvidia" "$3"' _ "$out" "$rc" "$N/installed"

    computer two; echo "6.12.200+deb13-amd64" > "$N/built-for"
    out=$(kn install < /dev/null); rc=$?
    check "built for a newer kernel than the one running: kept, and said" bash -c \
        '[ "$2" = 0 ] && grep -q "built for kernel 6.12.200+deb13-amd64, not for the one running now" <<<"$1"' _ "$out" "$rc"

    # Secure Boot
    computer two; secure_boot
    check "Secure Boot on is read from the kernel's lockdown" has "$(kn)" "^Secure Boot: on$"
    out=$(echo "correct horse battery" | kn install); rc=$?
    check "Secure Boot: the key DKMS signed with is handed to the firmware, with the password typed twice" bash -c \
        '[ "$2" = 0 ] && grep -qx "mokutil --import $3/var/lib/dkms/mok.pub" "$4" && [ "$(cat "$5")" = "correct horse battery
correct horse battery" ]' _ "$out" "$rc" "$N/root" "$N/calls" "$N/mok-typed"
    check "Secure Boot: the step nobody can do for you is spelt out (the blue screen, Enroll MOK, the password)" bash -c \
        'grep -q "Perform MOK management" <<<"$1" && grep -q "Enroll MOK, Continue, Yes" <<<"$1" && grep -q "Nobody can do that step for you" <<<"$1" && grep -q "does not load" <<<"$1"' _ "$out"
    check "the password is not echoed into the log" hasnt "$out" "correct horse"
    echo "/var/lib/dkms/mok.pub is already in the enrollment request" > "$N/keystate"
    check "the read-out: the key waits for you at the next start" has "$(kn)" "^Signing key: waiting for you at the next start$"
    echo "/var/lib/dkms/mok.pub is already enrolled" > "$N/keystate"
    check "the read-out after the blue screen: enrolled" has "$(kn)" "^Signing key: enrolled$"
    : > "$N/calls"
    out=$(echo "correct horse battery" | kn enrol)
    check "enrol when the key is enrolled already: nothing asked of the firmware again" bash -c \
        'grep -q "already enrolled" <<<"$1" && ! grep -q "mokutil --import" "$2"' _ "$out" "$N/calls"
    check "remove with an enrolled key says the key stays and does no harm" has "$(kn remove)" "signing key stays enrolled"

    computer two; secure_boot
    out=$(echo "short" | kn install); rc=$?
    check "Secure Boot with a password that is too short: the driver is installed, the firmware is not asked, and what to run is said" bash -c \
        '[ "$2" = 0 ] && grep -q "no password of 8 characters or more" <<<"$1" && grep -q "kite-nvidia enrol" <<<"$1" && ! grep -q "mokutil --import" "$3"' _ "$out" "$rc" "$N/calls"
    out=$(echo "a longer password" | kn enrol); rc=$?
    check "enrol later: asks the firmware then" bash -c '[ "$2" = 0 ] && grep -q "waits to be enrolled" <<<"$1" && grep -q "mokutil --import" "$3"' _ "$out" "$rc" "$N/calls"
    : > "$N/mok-fails"
    out=$(echo "a longer password" | kn enrol); rc=$?
    check "the firmware refuses the request: said plainly, with what it means" bash -c '[ "$2" = 1 ] && grep -q "did not take the request" <<<"$1" && grep -q "will not load" <<<"$1"' _ "$out" "$rc"
    computer two
    check "enrol with Secure Boot off: nothing needs enrolling" has "$(kn enrol < /dev/null)" "Secure Boot is off: nothing needs enrolling"
    computer two; rm -f "$G/sys/kernel/security/lockdown"; mkdir -p "$G/sys/firmware/efi/efivars"
    printf '\006\000\000\000\001' > "$G/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"
    check "Secure Boot is also read from the firmware's own variable (no lockdown file)" has "$(kn)" "^Secure Boot: on$"
else
    echo "  (skipped: install and remove need root)"
fi

echo "== kite-power: a second graphics chip may sleep plugged in too (TLP drop-in)"
KP=$REPO/packages/kite-system/usr/sbin/kite-power
P=$T/p; mkdir -p "$P/bin" "$P/tlp"
printf '#!/bin/sh\necho "tlp $*" >> "%s/calls"\n' "$P" > "$P/bin/tlp"
printf '#!/bin/sh\necho "systemctl $*" >> "%s/calls"\n' "$P" > "$P/bin/systemctl"
chmod 755 "$P"/bin/*
kp_status() { KITE_SYS="$G/sys" KITE_RUN="$P/run" KITE_ETC="$P/etc" KITE_VAR="$P/var" KITE_TLP_BOOST="$P/tlp/61-kite-boost.conf" \
       KITE_HIBERNATE_CONF="$P/70-kite-hibernate.conf" KITE_LID_SLEEP="$P/90-kite-no-hibernate.conf" PATH="$P/bin:$PATH" python3 "$KP"; }
kp_apply() { : > "$P/calls"; KITE_SYS="$G/sys" KITE_RUN="$P/run" KITE_ETC="$P/etc" KITE_VAR="$P/var" \
       KITE_TLP_BOOST="$P/tlp/61-kite-boost.conf" KITE_HIBERNATE_CONF="$P/70-kite-hibernate.conf" KITE_LID_SLEEP="$P/90-kite-no-hibernate.conf" \
       PATH="$P/bin:$PATH" python3 -c 'import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("kp", sys.argv[1]); kp = importlib.util.module_from_spec(importlib.util.spec_from_loader("kp", loader))
loader.exec_module(kp); kp.apply()' "$KP"; }
DROP=$P/tlp/63-kite-gpu.conf
tlp_calls() { grep -c "^tlp " "$P/calls"; }
enable() { sed -n 's/^RUNTIME_PM_ENABLE="\(.*\)"$/\1/p' "$DROP" 2>/dev/null; }

fresh; chip 0000:00:02.0 0x030000 0x8086 0x3185 i915 1 active; rm -f "$DROP"
out=$(kp_apply)
check "the Chromebook (one chip): no drop-in, TLP not run again, nothing said" bash -c '[ ! -e "$1" ] && [ "$2" = 0 ] && ! grep -q "graphics" <<<"$3"' _ "$DROP" "$(tlp_calls)" "$out"
check "the Chromebook: the read-out says there is nothing to keep asleep" has "$(kp_status)" "^Second GPU:   none to keep asleep"

fresh; intel; nvidia nouveau; part 0000:01:00.2 0x0c0330 0x10de; part 0000:01:00.3 0x0c8000 0x10de
out=$(kp_apply)
check "Intel + NVIDIA: every function of the chip's slot (chip, sound, USB-C, its controller) in RUNTIME_PM_ENABLE, the Intel chip not" \
    is "$(enable)" "01:00.0 01:00.1 01:00.2 01:00.3"
check "... and TLP applies it at once, following the charger; apply says so" bash -c \
    '[ "$(grep "^tlp " "$1")" = "tlp start" ] && grep -q "TLP graphics drop-in written" <<<"$2"' _ "$P/calls" "$out"
check "the drop-in is read after KiteOS's own files (60, 61, 62) and says who wrote it" bash -c \
    '[ "$(basename "$1")" \> 62-kite-balanced.conf ] && head -1 "$1" | grep -q "^# Written by kite-power"' _ "$DROP"
kp_apply > /dev/null
check "applied again (the next charger change): nothing written, TLP not run again" is "$(tlp_calls)" 0
check "the read-out names the functions" has "$(kp_status)" "^Second GPU:   01:00.0 01:00.1 01:00.2 01:00.3 may sleep when idle, plugged in too$"
nvidia_own() { rm "$G/sys/bus/pci/devices/0000:01:00.0/driver"; mkdir -p "$G/sys/bus/pci/drivers/nvidia"; ln -s "$G/sys/bus/pci/drivers/nvidia" "$G/sys/bus/pci/devices/0000:01:00.0/driver"; }
nvidia_own; kp_apply > /dev/null
check "the same with NVIDIA's own driver (TLP's deny list leaves only nouveau and radeon alone): unchanged" is "$(enable)" "01:00.0 01:00.1 01:00.2 01:00.3"

fresh; amd_inside; amd_card 0 0x030000
kp_apply > /dev/null
check "AMD + AMD: the card's slot only, never the processor's own devices beside the AMD chip inside it" is "$(enable)" "03:00.0 03:00.1"
fresh; amd_inside; nvidia nouveau
kp_apply > /dev/null
check "AMD + NVIDIA: the NVIDIA slot only" is "$(enable)" "01:00.0 01:00.1"
fresh; intel i915 -; nvidia nouveau -
kp_apply > /dev/null
check "no boot_vga anywhere: the chip that is not in the processor" is "$(enable)" "01:00.0 01:00.1"

fresh; intel i915 0; nvidia nvidia 1 0x030000
out=$(kp_apply)
check "a desktop computer with the monitor on the card: the earlier drop-in is removed and TLP told" bash -c \
    '[ ! -e "$1" ] && [ "$2" = 1 ] && grep -q "TLP graphics drop-in removed" <<<"$3"' _ "$DROP" "$(tlp_calls)" "$out"
fresh; chip 0000:00:01.0 0x030000 0x1af4 0x1050 virtio-pci 1 active
kp_apply > /dev/null
check "a virtual machine's one display: nothing" test ! -e "$DROP"
check "kite-system's purge removes the drop-in" grep -qx '        rm -f /etc/tlp.d/63-kite-gpu.conf' "$REPO/packages/kite-system/DEBIAN/postrm"
check "nothing new runs on a timer: the check is made by apply (start, charger, a chosen mode) and the read-out only" bash -c \
    '[ "$(grep -c "tune_gpu_sleep(" "$1")" = 3 ]' _ "$KP"

echo "== Settings > Graphics and the package"
fresh; intel; nvidia nouveau; mode saving
printf '[Desktop Entry]\nType=Application\nName=Great Game\nExec=/bin/true %%U\n' > "$A/game.desktop"
gpu apps add game.desktop > /dev/null
gpu > "$G/two.txt"
fresh; chip 0000:00:02.0 0x030000 0x8086 0x3185 i915 1 active; gpu > "$G/one.txt"
fresh; intel i915 0; nvidia nvidia 1 0x030000; gpu > "$G/card.txt"
fresh; intel; nvidia -; gpu > "$G/nodriver.txt"
gpu apps remove game.desktop > /dev/null
check "Settings > Graphics reads kite-gpu's and kite-nvidia's own words, and says the costs before anything is installed" python3 - "$KS" "$G" <<'PY'
import importlib.machinery, importlib.util, sys
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.dirname(sys.argv[1])))
from kitesettings import graphics as m  # noqa: E402
g = sys.argv[2]
two = m.gpu_state(open(g + "/two.txt").read())
assert len(two["chips"]) == 2 and two["choice"] and two["asleep"] and two["saving"] and not two["screen"], two
assert two["chips"][1] == {"name": "NVIDIA graphics (10de:25a2)", "kind": "dedicated", "driver": "nouveau",
                           "power": "asleep (D3cold)", "role": "not the desktop's"}, two["chips"][1]
assert two["apps"] == [("game.desktop", "Great Game", "ok")], two["apps"]
assert m.summary(two) == "Two graphics chips: the dedicated one is asleep"
one = m.gpu_state(open(g + "/one.txt").read())
assert len(one["chips"]) == 1 and not one["choice"] and not one["screen"] and m.summary(one) == "One graphics chip", one
card = m.gpu_state(open(g + "/card.txt").read())
assert card["screen"] and not card["choice"] and m.summary(card) == "2 graphics chips", card
nd = m.gpu_state(open(g + "/nodriver.txt").read())
assert nd["choice"] and nd["no_driver"] and m.summary(nd) == "Two graphics chips: the dedicated one is without a driver", nd
assert m.gpu_state("App: a.desktop | A | changed")["apps"] == [("a.desktop", "A", "changed")]
assert m.gpu_state("") == {"chips": [], "choice": False, "screen": False, "no_driver": False, "asleep": False,
                           "saving": False, "apps": []} and m.summary(m.gpu_state("")) == "No graphics chip was found"
n = m.nvidia_state("NVIDIA chip: none")
assert n["chip"] is False and m.nvidia_state("")["chip"] is False
n = m.nvidia_state("NVIDIA chip: 10de:25a2 at 0000:01:00.0\nSecond graphics chip: yes\nDriver in use: nouveau (the open driver)\n"
                   "NVIDIA's own driver: not installed\nSecure Boot: on\nRestart needed: no")
assert n == {"chip": True, "installed": False, "loaded": False, "open": True, "secure_boot": True, "key": "",
             "live": False, "restart": False}, n
assert m.needs_password(n)
n = m.nvidia_state("NVIDIA chip: 10de:25a2 at 0000:01:00.0\nDriver in use: nvidia 550.163.01 (NVIDIA's own)\n"
                   "NVIDIA's own driver: installed (nvidia-driver 550.163.01-2)\nSecure Boot: on\n"
                   "Kernel module: built for this kernel\nSigning key: enrolled\nLive session: yes\nRestart needed: yes")
assert n["installed"] and n["loaded"] and n["key"] == "enrolled" and n["live"] and n["restart"] and not m.needs_password(n), n
assert not m.needs_password(m.nvidia_state("NVIDIA chip: x\nSecure Boot: off"))
assert m.needs_password(m.nvidia_state("NVIDIA chip: x\nSecure Boot: on\nSigning key: waiting for you at the next start"))
# what the window promises before Install is pressed
assert "200 MB" in m.COST and "0.7 GB" in m.COST and "every kernel update" in m.COST and "changes nothing" in m.COST
assert "not free software" in m.ABOUT and "non-free" in m.ABOUT and "open driver" not in m.ABOUT
PY
check "NVIDIA's page: its first sentence says which driver drives the chip in each state (kite-nvidia's own read-outs)" python3 - "$KS" "$G" <<'PY'
import importlib.machinery, importlib.util, os, sys
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.dirname(sys.argv[1])))
from kitesettings import graphics as m  # noqa: E402
g = sys.argv[2]
def words(text): return m.driver_words(m.nvidia_state(text))
assert words(open(g + "/nv-open.txt").read()) == "KiteOS drives this chip with the open driver (nouveau)."
if os.path.exists(g + "/nv-installed.txt"):     # written by the root-only part above
    w = words(open(g + "/nv-installed.txt").read())
    assert w == "The open driver (nouveau) drives this chip until the next start; then NVIDIA's own driver takes over.", w
    assert words(open(g + "/nv-running.txt").read()) == "NVIDIA's own driver drives this chip."
    w = words(open(g + "/nv-removed.txt").read())
    assert w.startswith("NVIDIA's own driver still drives this chip until the next start; then the open driver"), w
# after a restart with Secure Boot on and the key not enrolled: nouveau is blacklisted, NVIDIA's module refused
w = words("NVIDIA chip: 10de:25a2 at 0000:01:00.0\nDriver in use: none\nNVIDIA's own driver: installed (nvidia-driver 550.163.01-2)\n"
          "Secure Boot: on\nSigning key: not enrolled\nRestart needed: yes")
assert w == "NVIDIA's own driver is installed but not running, so this chip has no driver now: the computer's firmware has not accepted its key yet.", w
assert words("NVIDIA chip: 10de:25a2 at 0000:01:00.0\nDriver in use: none\nNVIDIA's own driver: not installed").startswith("This chip has no driver now")
for text in ("Driver in use: nvidia 550 (NVIDIA's own)\nNVIDIA's own driver: installed (x 1)",
             "Driver in use: nouveau (the open driver)\nNVIDIA's own driver: installed (x 1)\nRestart needed: yes",
             "Driver in use: nvidia 550 (NVIDIA's own)\nNVIDIA's own driver: not installed\nRestart needed: yes",
             "Driver in use: none\nNVIDIA's own driver: installed (x 1)\nRestart needed: yes"):
    assert "drives this chip with the open driver" not in words(text), text
assert "cannot do that step for you" in m.SECURE and "Enroll MOK" in m.SECURE and "no driver at all" in m.SECURE
assert "Battery saver" in m.SAVER and "Balanced or Best performance" in m.SAVER
assert m.nvidia_tool() == "/usr/lib/kite/kite-nvidia" and m.gpu_tool() == "kite-gpu"
PY
check "the helper's own figures match the window's (measured 2026-12-01: 58 packages, 194 MB, about 0.7 GB)" bash -c \
    'grep -q "58 packages, a 194 MB download, about 0.7 GB" "$1"' _ "$KN"
check "polkit: an administrator's password every time, for kite-nvidia only" bash -c \
    'grep -q "<allow_active>auth_admin</allow_active>" "$1" && grep -q "<allow_any>auth_admin</allow_any>" "$1" && grep -q "exec.path\">/usr/lib/kite/kite-nvidia<" "$1" && grep -q "action id=\"org.kiteos.graphics\"" "$1" && ! grep -q "auth_admin_keep\|>yes<" "$1"' _ "$POLICY"
check "Settings > Graphics is a page of KiteOS Settings, shown only where there is a choice; the old window is gone" bash -c \
    'grep -q "\"graphics\"" "$(dirname "$1")/__init__.py" && grep -q "def available" "$2" && grep -q "worth_showing" "$2" && [ ! -e "$3" ]' \
    _ "$KS" "$PAGE" "$REPO/packages/kite-desktop/usr/bin/kite-graphics-settings"
check "the two programs are Python that compiles, and start with the interpreter line; so does the page's data" bash -c \
    'for f in "$1" "$2"; do head -1 "$f" | grep -qx "#!/usr/bin/python3" || exit 1; python3 -m py_compile "$f" || exit 1; done; python3 -m py_compile "$3" || exit 1; find "$(dirname "$1")" "$(dirname "$2")" "$(dirname "$3")" -name __pycache__ -prune -exec rm -rf {} +' _ "$KG" "$KN" "$KS"
check "the two programs are executable (git carries the mode)" bash -c '[ -x "$1" ] && [ -x "$2" ]' _ "$KG" "$KN"
# (An opt-in extra that build.sh keeps off the ISO may bring DKMS: Wi-Fi
# channels builds its Intel driver with it, only where someone adds it.)
check "NVIDIA's own driver is not on the ISO and no package on it depends on it (the open driver's firmware is)" bash -c \
    'if grep -v "^#" "$1"/*.chroot | grep -qE "nvidia-(driver|kernel|detect)|dkms|linux-headers"; then exit 1; fi
     for c in "$2"/packages/*/DEBIAN/control; do
         p=${c%/DEBIAN/control}; p=${p##*/}
         grep -q "^rm -f live/config/packages.chroot/${p}_" "$2/build.sh" && continue
         if grep -qiE "nvidia-driver|dkms" "$c"; then echo "  $p depends on it" >&2; exit 1; fi
     done
     grep -qx firmware-nvidia-graphics "$1/kite-firmware.list.chroot"' _ "$LISTS" "$REPO"
check "no background service, timer or autostart entry came with it" bash -c \
    '! grep -rlE "kite-gpu|kite-nvidia|kite-graphics" "$1"/packages/*/usr/lib/systemd "$1"/packages/*/etc/xdg/autostart 2>/dev/null | grep -q .' _ "$REPO"
check "kite-gpu runs nothing in a loop: no sleep, no timer" bash -c '! grep -qE "time\.sleep|timeout_add|while True" "$1" "$2"' _ "$KG" "$KN"

echo "== kite-gpu-quirks: settings a few graphics chips need, by driver"
GQ=$REPO/packages/kite-shell/usr/lib/kite/shell/kite-gpu-quirks
GQT=$REPO/packages/kite-shell/usr/share/kite/hardware/gpu-quirks
SESS=$REPO/packages/kite-shell/usr/lib/kite/shell/kite-session
Q=$T/gq; mkdir -p "$Q/conf"
# drm CARD DRIVER BOOT VENDOR DEVICE [CONNECTOR...]   ("-": no such file; the driver "-": none)
# each made-up /sys a new folder (nothing is deleted)
QN=0
drmfresh() { QN=$((QN + 1)); QS=$Q/sys$QN; mkdir -p "$QS/class/drm" "$QS/drivers"; }
drm() {
    local c=$1 drv=$2 boot=$3 ven=$4 dev=$5 d; shift 5
    d=$QS/devices/$c; mkdir -p "$d" "$QS/class/drm/$c"; ln -s "$d" "$QS/class/drm/$c/device"
    if [ "$drv" != - ]; then mkdir -p "$QS/drivers/$drv"; ln -s "$QS/drivers/$drv" "$d/driver"; fi
    [ "$boot" = - ] || echo "$boot" > "$d/boot_vga"
    [ "$ven" = - ] || echo "$ven" > "$d/vendor"
    [ "$dev" = - ] || echo "$dev" > "$d/device"
    for k in "$@"; do mkdir -p "$QS/class/drm/$c-$k"; done
}
gq() { env -u GSK_RENDERER -u KITE_GPU_QUIRK_VARS -u WLR_DRM_DEVICES KITE_SYS="$QS" KITE_GPU_QUIRKS="${GQTABLE:-$GQT}" KITE_GPU_QUIRKS_CONF="$Q/conf/gpu-quirks.conf" sh "$GQ" "$@"; }
gq_env() { env KITE_SYS="$QS" KITE_GPU_QUIRKS="${GQTABLE:-$GQT}" KITE_GPU_QUIRKS_CONF="$Q/conf/gpu-quirks.conf" sh "$GQ" "$@"; }
rm -f "$Q/conf/gpu-quirks.conf"

drmfresh; drm card0 i915 1 0x8086 0x3185 eDP-1
check "the Chromebook (Intel, i915): no setting at all" test -z "$(gq env)"
check "... and the facts say so, with the chip" bash -c \
    '[ "$(printf "%s\n" "$1" | head -n1)" = "Graphics chip the desktop runs on: card0, driver i915, PCI 8086:3185" ] && printf "%s\n" "$1" | grep -qx "Graphics fixes in use: none"' _ "$(gq show)"
drmfresh; drm card0 bochs-drm - 0x1234 0x1111 Virtual-1
check "a QEMU VM's standard VGA (bochs-drm, no 3D): GTK 4 draws with cairo" test "$(gq env)" = GSK_RENDERER=cairo
check "... and the facts name the setting with KiteOS's reason and its source" bash -c \
    'printf "%s\n" "$1" | grep -q "^GSK_RENDERER=cairo (KiteOS: No 3D graphics.* https://"' _ "$(gq show)"
drmfresh; drm card0 simple-framebuffer - - - Unknown-1
check "no graphics driver yet (nomodeset, the firmware's frame buffer: simpledrm, not on PCI): cairo too" test "$(gq env)" = GSK_RENDERER=cairo
check "... the facts say the chip is not on PCI" bash -c 'printf "%s\n" "$1" | grep -qx "Graphics chip the desktop runs on: card0, driver simple-framebuffer, not on PCI"' _ "$(gq show)"
drmfresh; drm card0 amdgpu 1 0x1002 0x1638 eDP-1; drm card1 nouveau - 0x10de 0x25a2
check "AMD laptop with an NVIDIA chip: no setting (neither has a known problem)" test -z "$(gq env)"
drmfresh; drm card0 qxl 1 0x1b36 0x0100 Virtual-1; drm card1 i915 - 0x8086 0x46a6
check "two chips: the one the firmware started the screen on (boot_vga) counts (qxl here: cairo)" test "$(gq env)" = GSK_RENDERER=cairo
drmfresh; drm card0 i915 1 0x8086 0x46a6 eDP-1; drm card1 qxl - 0x1b36 0x0100
check "two chips: a second chip with a problem does not count while the screen is on the other (nothing set)" test -z "$(gq env)"
drmfresh; drm card0 i915 - 0x8086 0x46a6; drm card1 bochs-drm - 0x1234 0x1111 eDP-1
check "no boot_vga anywhere: the chip with the built-in screen (eDP) counts" test "$(gq card | cut -f1,2)" = "$(printf 'card1\tbochs-drm')"
check "WLR_DRM_DEVICES (the chip wlroots is told to use) comes first" \
    test "$(env WLR_DRM_DEVICES=/dev/dri/card0:/dev/dri/card1 KITE_SYS="$QS" KITE_GPU_QUIRKS="$GQT" sh "$GQ" card | cut -f1)" = card0
drmfresh
check "no graphics card at all: nothing set, nothing fails" bash -c '[ -z "$1" ] && printf "%s\n" "$2" | grep -q "none found"' _ "$(gq env)" "$(gq show)"

drmfresh; drm card0 bochs-drm - 0x1234 0x1111 Virtual-1
check "yours win: GSK_RENDERER already in the session's environment is left as it is" test -z "$(GSK_RENDERER=ngl gq_env env)"
check "... and the facts say the session has its own" bash -c 'printf "%s\n" "$1" | grep -qx "GSK_RENDERER: not set by KiteOS, the session already has GSK_RENDERER=ngl"' _ "$(GSK_RENDERER=ngl gq_env show)"
check "one kite-session set itself (KITE_GPU_QUIRK_VARS names it) is KiteOS's, not yours" \
    test "$(GSK_RENDERER=cairo KITE_GPU_QUIRK_VARS=GSK_RENDERER gq_env env)" = GSK_RENDERER=cairo
printf '# mine\nGSK_RENDERER=ngl\n' > "$Q/conf/gpu-quirks.conf"
check "yours win: ~/.config/kite/gpu-quirks.conf sets another value" test "$(gq env)" = GSK_RENDERER=ngl
check "... and the facts say it is yours" bash -c 'printf "%s\n" "$1" | grep -q "^GSK_RENDERER=ngl (yours, from "' _ "$(gq show)"
printf 'GSK_RENDERER=\n' > "$Q/conf/gpu-quirks.conf"
check "yours win: \"GSK_RENDERER=\" switches KiteOS's setting off" test -z "$(gq env)"
check "... and the facts say so" bash -c 'printf "%s\n" "$1" | grep -q "^GSK_RENDERER: KiteOS.s setting switched off in "' _ "$(gq show)"
drmfresh; drm card0 i915 1 0x8086 0x46a6 eDP-1
printf 'QT_QUICK_BACKEND=software\nBAD KEY=1\nX=$(touch %s/ran)\nY="quoted"\n1Z=2\n' "$Q" > "$Q/conf/gpu-quirks.conf"
check "your file can add a setting KiteOS's table does not have; lines that are not plain KEY=VALUE are left out, never run" bash -c \
    '[ "$1" = QT_QUICK_BACKEND=software ] && [ ! -e "$2/ran" ]' _ "$(gq env)" "$Q"
rm -f "$Q/conf/gpu-quirks.conf"
printf 'i915\t*\tGOOD=1 bad\tBAD-KEY=1 SPACE=a\tb\twhy\thttps://example.org\nqxl\t8086:*\tWRONG=1\twhy\thttps://example.org\ni915\t8086:46a6\tRIGHT=1\twhy\thttps://example.org\n' > "$Q/table"
check "a table line's settings that are not plain KEY=VALUE are skipped; the PCI pattern must match too" \
    test "$(GQTABLE=$Q/table gq env | sort | tr '\n' ' ')" = "GOOD=1 RIGHT=1 "
check "the table: every line has five fields (driver, PCI, settings, why, a link), plain settings" bash -c \
    "! grep -v '^#' '$GQT' | grep . | grep -vqP '^[^\t ]+\t[^\t ]+\t[A-Za-z_][A-Za-z0-9_]*=[A-Za-z0-9._,:/=+@-]*( [A-Za-z_][A-Za-z0-9_]*=[A-Za-z0-9._,:/=+@-]*)*\t[^\t]+\thttps://\S+\$'"
check "the table covers the adapters without 3D the kernel has (none of them has a render node) and the phone's display, nothing else" bash -c \
    "[ \"\$(grep -v '^#' '$GQT' | grep . | cut -f1 | sort | tr '\n' ' ')\" = 'ast bochs-drm cirrus* exynos7885-decon hyperv_drm mgag200 qxl simple-framebuffer vboxvideo ' ]"
check "kite-session applies them before Wayfire starts, logs them, and names them in KITE_GPU_QUIRK_VARS" bash -c \
    "[ \"\$(grep -n 'kite-gpu-quirks env' '$SESS' | cut -d: -f1)\" -lt \"\$(grep -n '^exec wayfire' '$SESS' | cut -d: -f1)\" ] && grep -q '^export KITE_GPU_QUIRK_VARS' '$SESS' && grep -q 'graphics setting for this chip' '$SESS'"
# kite-session's own lines, with a stand-in that also prints a bad key
sed -n '/^KITE_GPU_QUIRK_VARS=""/,/^export KITE_GPU_QUIRK_VARS/p' "$SESS" | sed "s#/usr/lib/kite/shell/kite-gpu-quirks#$Q/fake-gq#g" > "$Q/part.sh"
printf '#!/bin/sh\nprintf "GSK_RENDERER=cairo\\nBAD-KEY=1\\n"\n' > "$Q/fake-gq"; chmod 755 "$Q/fake-gq"
check "kite-session exports what kite-gpu-quirks prints (a bad key never), and notes them for kite-autostart" \
    test "$(env -u GSK_RENDERER NODEVICE_SELECT= sh -c ". '$Q/part.sh' >/dev/null; printf '%s|%s' \"\$GSK_RENDERER\" \"\$KITE_GPU_QUIRK_VARS\"")" = "cairo|GSK_RENDERER"
mkdir -p "$Q/one" "$Q/two"; : > "$Q/one/renderD128"; : > "$Q/two/renderD128"; : > "$Q/two/renderD129"
layer() { env -u NODEVICE_SELECT -u KITE_GPU_QUIRK_VARS KITE_DRI="$1" sh -c ". '$Q/part.sh' >/dev/null; printf '%s|%s' \"\${NODEVICE_SELECT-unset}\" \"\$KITE_GPU_QUIRK_VARS\""; }
check "one graphics chip: Mesa's layer that chooses among several is left out (it wakes Xwayland), for services too" \
    test "$(layer "$Q/one")" = "1|GSK_RENDERER NODEVICE_SELECT"
check "two graphics chips: it stays" test "$(layer "$Q/two")" = "unset|GSK_RENDERER"
check "kite-autostart passes them on to apps D-Bus and systemd start" \
    grep -q 'os.environ.get("KITE_GPU_QUIRK_VARS", "").split()' "$REPO/packages/kite-shell/usr/lib/kite/shell/kite-autostart"
check "Report a problem's facts show the chip and its settings, and the fixes for this computer" bash -c \
    "grep -q 'GPU_QUIRKS, \"show\"' '$REPO/packages/kite-shell/usr/lib/kite/shell/kitesettings/report.py' && grep -q 'QUIRKS, \"list\"' '$REPO/packages/kite-shell/usr/lib/kite/shell/kitesettings/report.py'"

echo
echo "graphics tests: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
