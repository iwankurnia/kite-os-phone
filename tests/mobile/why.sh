#!/bin/bash
# Where the time of a gliding frame goes: a profile of the app with the names of
# GTK's, Cairo's and Pixman's functions, and the same list on older commits.
# In GitHub Actions: gh workflow run mobile.yml --ref BRANCH -f only=why
#   tests/mobile/why.sh [GOOD BAD]      with two commits: which one between them made it dearer
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
sudo sysctl -q kernel.perf_event_paranoid=-1 kernel.kptr_restrict=0
docker build -q -t kite-mobile-ci-why - <<'D'
FROM kite-mobile-ci
RUN echo 'deb http://deb.debian.org/debian-debug trixie-debug main' > /etc/apt/sources.list.d/debug.list && apt-get update -q \
 && apt-get install -y -q --no-install-recommends linux-perf \
 && for p in libgtk-3-0t64 libcairo2 libpixman-1-0 libglib2.0-0t64; do apt-get install -y -q --no-install-recommends $p-dbgsym || true; done \
 && { apt-get install -y -q --no-install-recommends libc6-dbg || true; }
D
MOBILE_IMAGE=kite-mobile-ci-why MOBILE_DOCKER="--security-opt seccomp=unconfined --cap-add PERFMON --cap-add SYS_PTRACE" \
    "$HERE/run.sh" why --perf why
[ $# = 2 ] || exit 0
cat > /tmp/one-commit.sh <<'S'
#!/bin/bash
cp -r /tmp/plugins . 2>/dev/null || true
sudo rm -rf /tmp/one; timeout 240 tests/mobile/run.sh /tmp/one --perf > /tmp/one.log 2>&1
git checkout -q -- . ; rm -rf plugins
ms=$(jq -r '.fling.median_ms' /tmp/one/perf.json 2>/dev/null) || ms=
[ -n "$ms" ] || { echo "$(git log -1 --format='%h %s' | cut -c1-90): no answer: $(tail -n 1 /tmp/one.log | cut -c1-150)"; exit 125; }
echo "$(git log -1 --format='%h %s' | cut -c1-90): $ms ms"
awk "BEGIN { exit !($ms < 9) }"
S
chmod +x /tmp/one-commit.sh
cp -r plugins /tmp/plugins
git worktree add -q --detach /tmp/older "$2"
cd /tmp/older
/tmp/one-commit.sh || true
git checkout -q --detach "$1"; /tmp/one-commit.sh || { echo "the good commit is not good on this machine"; exit 0; }
git bisect start -q "$2" "$1" -- kiteos/src/packages/kite-mobile kiteos/src/packages/kite-shell tests/mobile
git bisect run /tmp/one-commit.sh || true
