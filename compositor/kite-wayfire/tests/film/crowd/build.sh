#!/bin/bash
# build.sh OUT: the crowd (crowd.c) into the folder OUT
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd) own=$(cd "$(dirname "$0")/../protocols" && pwd) std=/usr/share/wayland-protocols
mkdir -p "$1/gen"; cd "$1"
while read -r name xml; do
    wayland-scanner client-header "$xml" "gen/$name.h"
    wayland-scanner private-code "$xml" "gen/$name.c"
done <<LIST
xdg-shell $std/stable/xdg-shell/xdg-shell.xml
layer-shell $own/wlr-layer-shell-unstable-v1.xml
server-decoration $own/server-decoration.xml
xdg-decoration $std/unstable/xdg-decoration/xdg-decoration-unstable-v1.xml
gtk-shell $own/gtk-shell.xml
foreign-toplevel $own/wlr-foreign-toplevel-management-unstable-v1.xml
xdg-activation $std/staging/xdg-activation/xdg-activation-v1.xml
text-input $std/unstable/text-input/text-input-unstable-v3.xml
input-method $std/unstable/input-method/input-method-unstable-v1.xml
idle-inhibit $std/unstable/idle-inhibit/idle-inhibit-unstable-v1.xml
screencopy $own/wlr-screencopy-unstable-v1.xml
viewporter $std/stable/viewporter/viewporter.xml
LIST
gcc -std=gnu17 -g -O1 -w -Igen -o crowd "$here/crowd.c" gen/*.c -lwayland-client
