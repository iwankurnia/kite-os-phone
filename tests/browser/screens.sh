#!/bin/bash
# In the browser's test container, as root: KiteOS and kite-browser laid over
# the system, a server with pages of our own, then the pictures of every screen
# with the kit's harness (tests/mobile).   screens.sh OUT [NAME ...]
set -euo pipefail
out=$1
shift
cp -a /repo/tests/mobile /tmp/mobile
rm -f /tmp/mobile/screens/*
cp /repo/tests/browser/screens/*.screen /tmp/mobile/screens/
# one more word for its steps: "hold X Y", a long press at a place in a page
python3 - <<'P'
path = "/tmp/mobile/inside.py"
text = open(path, encoding="utf-8").read()
there = '    elif word == "drag":\n'
assert there in text
open(path, "w", encoding="utf-8").write(text.replace(there, """    elif word == "hold":
        x, y = (float(v) for v in rest.split())
        session.touch(x, y)
        time.sleep(0.9)
        session.lift()
""" + there))
P
cp -a --no-preserve=ownership /repo/kiteos/src/packages/kite-browser/usr/. /usr/
mkdir -p /usr/lib/kite && cp -a --no-preserve=ownership /repo/kiteos/src/packages/kite-shell/usr/lib/kite/webapps /usr/lib/kite/
python3 - <<'P' &
import sys
sys.path.insert(0, "/repo/tests/browser")
import engine_test
engine_test.servers()
import time
time.sleep(100000)
P
server=$!
trap 'kill $server 2>/dev/null' EXIT
for _ in $(seq 100); do curl -s -o /dev/null https://news.test/ && break; sleep 0.2; done
# one profile with the lists compiled, a history and tabs, copied for every screen
mkdir -p /tmp/profile && chown kite /tmp/profile
setpriv --reuid=kite --regid=kite --init-groups env HOME=/tmp/profile GDK_BACKEND=x11 python3 -B /repo/tests/browser/prepare.py /tmp/profile
if [ "${1:-}" = textures ] || [ "${1:-}" = ways ]; then
    sed 's#/repo/tests/mobile#/tmp/mobile#g; s#/out#'"$out"'#' /repo/tests/mobile/lay-over.sh > /tmp/lay-over.sh
    bash /tmp/lay-over.sh kit-long > /dev/null || true
    exec setpriv --reuid=kite --regid=kite --init-groups env HOME=/home/kite PYTHONDONTWRITEBYTECODE=1 python3 "/repo/tests/browser/probe/$1.py" "$out"
fi
sed 's#/repo/tests/mobile#/tmp/mobile#g; s#/out#'"$out"'#' /repo/tests/mobile/lay-over.sh > /tmp/lay-over.sh
if [ "${1:-}" = drag ]; then            # a finger in a sheet, on the tabs and on a handle, without the pictures
    bash /tmp/lay-over.sh kit-long > /dev/null || true
    exec setpriv --reuid=kite --regid=kite --init-groups env HOME=/home/kite PYTHONDONTWRITEBYTECODE=1 python3 /repo/tests/browser/drag_test.py "$out"
fi
bash /tmp/lay-over.sh "$@" || bad=1
[ $# = 0 ] || exit "${bad:-0}"          # only some pictures
setpriv --reuid=kite --regid=kite --init-groups env HOME=/home/kite PYTHONDONTWRITEBYTECODE=1 python3 /repo/tests/browser/drag_test.py "$out" || bad=1
setpriv --reuid=kite --regid=kite --init-groups env HOME=/home/kite PYTHONDONTWRITEBYTECODE=1 python3 /repo/tests/browser/app_test.py "$out" || bad=1
exit "${bad:-0}"
