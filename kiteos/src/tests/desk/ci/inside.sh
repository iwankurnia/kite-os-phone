#!/bin/bash
# In the container (run.sh), as root: what the packages of this checkout bring to /etc and compile, then
# the program as an ordinary user. The desk lays their /usr over the system by itself.
set -euo pipefail
for etc in /repo/packages/*/etc; do cp -r "$etc/." /etc/; done
cp /repo/packages/*/usr/share/glib-2.0/schemas/* /usr/share/glib-2.0/schemas/ 2>/dev/null || true
glib-compile-schemas /usr/share/glib-2.0/schemas
sysctl -q kernel.apparmor_restrict_unprivileged_userns=0 fs.inotify.max_user_instances=1024 || true
mkdir -p /run/kite /var/lib/kite
# python3-dbusmock is in the image: the desk takes it from the root
as_kite() { setpriv --reuid=kite --regid=kite --init-groups env HOME=/home/kite USER=kite PYTHONDONTWRITEBYTECODE=1 KITE_DESK_TOOLS=/ KITE_DESK_DIR=/tmp/desks "$@"; }
program=$1
shift
over=(); [ ! -d /repo/plugins/usr ] || over=(--over /repo/plugins)      # this checkout's plug-ins (plugins.sh)
if [ "$program" = stress ] || [ "$program" = memory ]; then       # these want a desk that is up
    as_kite python3 /repo/tests/desk/desk up "$program" --soft --home /repo/tests/desk/home "${over[@]}"
    status=0
    as_kite python3 "/repo/tests/desk/$program" "$program" "$@" || status=$?
    as_kite python3 /repo/tests/desk/desk log "$program" > "/out/log-$program-$(date +%s).txt" || true
    as_kite python3 /repo/tests/desk/desk down "$program"
    exit "$status"
fi
as_kite python3 "/repo/tests/desk/$program" /out --soft "${over[@]}" "$@"
