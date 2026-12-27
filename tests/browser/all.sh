#!/bin/bash
# The browser's tests in its container, as root, one after the other (tools/local browser; the workflow does the
# same in steps of its own).   all.sh OUT [build] [engine] [apart] [phone[=PART]] [screens[=NAME,NAME]] [passwords[=PART]] [webapps[=PART,...]] [pin] [fields]      without a word: all of them
set -uo pipefail
cd /repo || exit 1
out=$1
shift
[ $# -gt 0 ] || set -- engine apart phone screens passwords webapps fields pin
export KITE_BROWSER_SOFTWARE=${KITE_BROWSER_SOFTWARE-1}
IN=kiteos/src/packages/kite-browser/usr
bad=0
echo "== build"
kiteos/src/scripts/build-browser.sh > "$out/build.log" 2>&1 || { tail -n 30 "$out/build.log"; exit 1; }
# The lists of today, kept for a day
if [ -z "$(find $IN/share/kite/browser/lists -name SHA256SUMS -mtime -1 2>/dev/null)" ]; then
    kiteos/src/scripts/fetch-browser-lists.sh || exit 1
fi
for part in "$@"; do
    echo "== $part"
    case $part in
        build) ;;
        engine) timeout 1700 python3 tests/browser/engine_test.py "$out" || bad=1 ;;
        apart) python3 -u tests/browser/apart_test.py "$out" || bad=1 ;;
        screens) mkdir -p "$out/screens"; chmod 777 "$out/screens"; bash tests/browser/screens.sh "$out/screens" || bad=1 ;;
        screens=*) mkdir -p "$out/screens"; chmod 777 "$out/screens"          # some of them: screens=held,across
                   IFS=, read -ra names <<< "${part#screens=}"; bash tests/browser/screens.sh "$out/screens" "${names[@]}" || bad=1 ;;
        textures) mkdir -p "$out/textures"; chmod 777 "$out/textures"; bash tests/browser/screens.sh "$out/textures" textures || bad=1 ;;
        passwords|passwords=*) for p in kite-shell kite-mobile kite-browser; do cp -a --no-preserve=ownership "kiteos/src/packages/$p/usr/." /usr/; done
                python3 -B tests/browser/test_passwords.py || bad=1
                install -d -o kite -g kite /home/kite
                setpriv --reuid=kite --regid=kite --init-groups env HOME=/home/kite GDK_BACKEND=x11 python3 -B tests/browser/prepare.py /home/kite
                only=${part#passwords}; python3 -u tests/browser/passwords_test.py "$out" ${only:+"${only#=}"} || bad=1 ;;
        phone|phone=*) for p in kite-system kite-shell kite-mobile kite-browser; do cp -a --no-preserve=ownership "kiteos/src/packages/$p/usr/." /usr/; done
                install -d -o kite -g kite /home/kite
                setpriv --reuid=kite --regid=kite --init-groups env HOME=/home/kite GDK_BACKEND=x11 python3 -B tests/browser/prepare.py /home/kite
                only=${part#phone}; python3 -u tests/browser/phone_test.py "$out" ${only:+"${only#=}"} || bad=1 ;;
        webapps|webapps=*) for p in kite-system kite-shell kite-mobile kite-browser; do cp -a --no-preserve=ownership "kiteos/src/packages/$p/usr/." /usr/; done
                install -d -o kite -g kite /home/kite
                python3 -B tests/browser/test_webapps.py || bad=1
                only=${part#webapps}; python3 -u tests/browser/webapps_test.py "$out" ${only:+"${only#=}"} || bad=1 ;;
        pin) bash tests/browser/pin_test.sh || bad=1 ;;
        ways) mkdir -p "$out/ways"; chmod 777 "$out/ways"; bash tests/browser/screens.sh "$out/ways" ways || bad=1 ;;     # every movement on film
        fields) for p in kite-shell kite-mobile kite-browser; do cp -a --no-preserve=ownership "kiteos/src/packages/$p/usr/." /usr/; done
                # the lists made beforehand: the spinner that turns meanwhile fills this compositor's memory (a picture a frame)
                install -d -o kite -g kite /home/kite
                setpriv --reuid=kite --regid=kite --init-groups env HOME=/home/kite GDK_BACKEND=x11 python3 -B tests/browser/prepare.py /home/kite
                python3 -u tests/browser/ime.py kite "$out" || bad=1 ;;
        drag) bash tests/browser/screens.sh "$out" drag || bad=1 ;;
        film) python3 -u tests/browser/probe/film.py "$out" || bad=1 ;;
        player) python3 -u tests/browser/probe/player.py "$out" ;;           # the real YouTube; by hand
        hidden) python3 -u tests/browser/probe/hidden.py "$out" || bad=1 ;;     # a page without a window: what WebKit does
        flash) python3 -u tests/browser/probe/flash.py "$out" || bad=1 ;;
        hiding) python3 -u tests/browser/probe/hiding.py "$out" || bad=1 ;;
        *) echo "all.sh: what is $part?" >&2; bad=1 ;;
    esac
done
[ $bad = 0 ] && echo "browser: all good" || echo "browser: FAILED: see above"
exit $bad
