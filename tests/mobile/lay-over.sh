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
for deb in /repo/plugins/*.deb /plugins/*.deb; do                          # KiteOS's own Wayfire plug-ins, built from the checkout
    if [ -f "$deb" ]; then dpkg-deb -x "$deb" /; fi
done
for film in /repo/plugins/*.so /plugins/*.so; do        # with KITE_FILM: the camera of the films, Wayfire's own plug-ins with our patches
    if [ -f "$film" ]; then install -m 644 "$film" "/usr/lib/$(uname -m)-linux-gnu/wayfire/"; fi
done
if [ -d /san/opt ]; then cp -a /san/opt/. /opt/; rm -f /usr/bin/wayfire; cp /san/usr/bin/wayfire /usr/bin/; ! [ -e /san/usr/lib/kite-watch.so ] || cp /san/usr/lib/kite-watch.so /usr/lib/; fi   # sanitise/build.sh's compositor
glib-compile-schemas /usr/share/glib-2.0/schemas 2>/dev/null || true
gtk-update-icon-cache -q -f /usr/share/icons/KiteOS || true
gtk-update-icon-cache -q -f /usr/share/icons/hicolor || true
python3 -m compileall -q /usr/lib/kite/ui /usr/lib/kite/mobile /usr/lib/kite/apps /usr/lib/kite/shell || true
chmod 755 /home/kite
mkdir -p /run/kite /var/lib/kite          # a KiteOS has them; what waits for a missing folder looks every 4 s
usermod -c 'Alex Morgan' kite          # a made-up person
echo v2026.12.16 > /var/lib/kite/release
program=inside.py
if [ "${1:-}" = --together ] || [ "${1:-}" = --film ] || [ "${1:-}" = --locks ] || [ "${1:-}" = --fluid ] || [ "${1:-}" = --power ] || [ "${1:-}" = --lock-busy ]; then echo kite:204118 | chpasswd; echo "kite 6" > /var/lib/kite/pins; fi
case ${1:-} in
    --together) program=together/together.py; shift ;;
    --film) program=together/film_lock.py; shift ;;
    --slow) program=together/slow.py; shift; touch /run/kite/touch-log ;;      # the compositor keeps one while this is there
    --locks) program=together/locks.py; shift ;;
    --fluid) program=fluid/ways.py; shift; chown kite /run/kite ;;            # Battery saver's file is the test's to write
    --power) program=together/power.py; shift ;;
    --first) program=together/first.py; shift ;;
    --turns) program=together/turns.py; shift ;;
    --starts) program=together/starts.py; shift ;;
    --deaf) program=together/deaf.py; shift ;;
    --late-x) program=together/late_x.py; shift ;;
    --moments) program=together/moments.py; shift ;;
    --short) program=together/short.py; shift ;;
    --lock-busy) program=together/lock_busy.py; shift
        chown -R kite /usr/lib/kite/mobile/phonelock ;;         # it breaks the page on purpose
    --perf) program=perf.py; shift ;;
    --touch) program=behave.py; shift ;;
    --typing) program=typing_toolkits.py; shift ;;
    --soak) program=soak.py; shift ;;
    --does) program=does.py; shift ;;
    --chip) program=chip.py; shift ;;
    --rest) program=rest.py; shift ;;
    --apps) program=apps.py; shift ;;
    --rings) program=together/rings.py; shift ;;
    --lock) program=lock/try.py; shift ;;
esac
if [ -n "${KITE_WATCH:-}" ]; then
	[ -e /usr/lib/kite-watch.so ] || gcc -shared -fPIC -O1 -g -o /usr/lib/kite-watch.so /repo/tests/mobile/sanitise/watch.c
	# what it found, all of it, and red then
	told() {
		local code=$?
		if grep -hs "^WATCH [0-9]" "$KITE_WATCH"/watch-*.txt | sed "s/^WATCH [0-9]*: //; s/([0-9]*\([,)]\)/(N\1/" | sort | uniq -c | sort -rn; then code=1; fi
		exit $code
	}
	trap told EXIT
	run=
fi
${run-exec} setpriv --reuid=kite --regid=kite --init-groups env HOME=/home/kite PYTHONDONTWRITEBYTECODE=1 \
    python3 /repo/tests/mobile/$program /out "$@"
