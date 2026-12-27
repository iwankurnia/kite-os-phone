#!/bin/bash
# In the container, as root: KiteOS's own programs from the checkout over the
# system (as tests/mobile/lay-over.sh does), then the films as an ordinary user.
#   container.sh UID GID OUT [SCENE ...]
set -euo pipefail
uid=$1 gid=$2
shift 2
cd /repo/kiteos/src/packages
for name in kite-system kite-shell kite-mobile; do
    for part in usr etc; do
        [ -d "$name/$part" ] && cp -a --no-preserve=ownership "$name/$part/." "/$part/"
    done
done
for deb in /debs/kite-wayfire_*.deb; do
    [ -f "$deb" ] && dpkg --force-all -i "$deb" >/dev/null && wayfire --version
done
# The whole compositor with the memory checker, our plug-ins with it (tests/mobile/sanitise/build.sh): run.sh builds nothing then
if [ -d /san/opt ]; then cp -a /san/opt/. /opt/; rm -f /usr/bin/wayfire; cp /san/usr/bin/wayfire /usr/bin/; cp /san/usr/lib/kite-watch.so /usr/lib/; export SANITISED=1; fi
glib-compile-schemas /usr/share/glib-2.0/schemas 2>/dev/null || true
gtk-update-icon-cache -q -f /usr/share/icons/KiteOS || true
exec setpriv --reuid="$uid" --regid="$gid" --clear-groups /repo/kiteos/src/compositor/kite-wayfire/tests/film/run.sh "$@"
