#!/bin/bash
# In the container, as root: KiteOS's own programs from the checkout over the
# system, KiteOS's Wayfire from /debs, then the films.
#   container.sh OUT [SCENE ...]
set -euo pipefail
repo=$(cd "$(dirname "$0")/../../../.." && pwd)
for part in usr etc; do
    [ -d "$repo/packages/kite-shell/$part" ] && cp -a --no-preserve=ownership "$repo/packages/kite-shell/$part/." "/$part/"
done
for deb in /debs/kite-wayfire_*.deb; do
    [ -f "$deb" ] && dpkg --force-all -i "$deb" >/dev/null
done
[ -d /over ] && cp -a --no-preserve=ownership /over/. /     # a Wayfire just built, not packed
wayfire --version
uid=${FILM_USER:-1000:1000}; uid=${uid%:*}
getent passwd "$uid" >/dev/null || echo "film:x:$uid:$uid::/tmp:/bin/bash" >>/etc/passwd       # Xwayland lets in who has a name
# Wayfire does not run as root. FILM_USER=uid:gid; rootless podman gives the devices to root alone: a user beside it then.
if [ -n "${FILM_USER:-}" ]; then
    user=(setpriv "--reuid=${FILM_USER%:*}" "--regid=${FILM_USER#*:}" --clear-groups)
else
    user=(unshare --user --map-user=1000 --map-group=1000)
fi
exec "${user[@]}" "$repo/compositor/kite-wayfire/tests/film/run.sh" "$@"
