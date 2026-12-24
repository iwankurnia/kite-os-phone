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
cp -a --no-preserve=ownership /repo/kiteos/src/packages/kite-browser/usr/. /usr/
python3 - <<'P' &
import sys
sys.path.insert(0, "/repo/tests/browser")
import engine_test
engine_test.servers()
import time
time.sleep(100000)
P
for _ in $(seq 100); do curl -s -o /dev/null https://news.test/ && break; sleep 0.2; done
# one profile with the lists compiled, a history and tabs, copied for every screen
mkdir -p /tmp/profile && chown kite /tmp/profile
setpriv --reuid=kite --regid=kite --init-groups env HOME=/tmp/profile GDK_BACKEND=x11 python3 -B /repo/tests/browser/prepare.py /tmp/profile
sed 's#/repo/tests/mobile#/tmp/mobile#g; s#/out#'"$out"'#' /repo/tests/mobile/lay-over.sh > /tmp/lay-over.sh
exec bash /tmp/lay-over.sh "$@"
