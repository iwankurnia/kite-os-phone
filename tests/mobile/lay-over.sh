#!/bin/bash
# In the container, as root: KiteOS's packages from the checkout over the
# system, as dpkg would put them, then the tests as an ordinary user.
set -euo pipefail
cd /repo/kiteos/src/packages
for name in kite-system kite-shell kite-mobile kite-storage kite-notes kite-firewall; do
    [ -d "$name" ] || continue
    for part in usr etc; do
        [ -d "$name/$part" ] && cp -a --no-preserve=ownership "$name/$part/." "/$part/"
    done
done
find /usr/lib/kite /usr/bin -name '*.py' -newer /etc/debian_version -exec chmod a+r {} +
for deb in /repo/plugins/*.deb; do                          # KiteOS's own Wayfire plug-ins, built from the checkout
    if [ -f "$deb" ]; then dpkg-deb -x "$deb" /; fi
done
glib-compile-schemas /usr/share/glib-2.0/schemas 2>/dev/null || true
gtk-update-icon-cache -q -f /usr/share/icons/KiteOS || true
python3 -m compileall -q /usr/lib/kite/ui /usr/lib/kite/mobile /usr/lib/kite/apps /usr/lib/kite/shell || true
chmod 755 /home/kite
usermod -c 'Alex Morgan' kite          # a made-up person
mkdir -p /var/lib/kite && echo v2026.12.16 > /var/lib/kite/release
program=inside.py
case ${1:-} in
    --perf) program=perf.py; shift ;;
    --touch) program=behave.py; shift ;;
    --typing) program=typing_toolkits.py; shift ;;
    --soak) program=soak.py; shift ;; --grow) program=grow.py; shift ;;
    --does) program=does.py; shift ;;
    --apps) program=apps.py; shift ;;
    --lock) program=lock/try.py; shift ;;
esac
exec setpriv --reuid=kite --regid=kite --init-groups env HOME=/home/kite PYTHONDONTWRITEBYTECODE=1 \
    python3 /repo/tests/mobile/$program /out "$@"
