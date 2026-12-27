#!/bin/bash
# All tests as GitHub runs them, on this computer (owner, 2026-12-25: "for testing use
# 1st choice in docker this laptop, then github"): the packages of the `test` job in
# .github/workflows/build-iso.yml in a debian:trixie container, as root in there, on a
# copy of what git has of this checkout (uncommitted changes too), without a network.
#
#   tests/local/run.sh                      everything (tests/run-all.sh)
#   tests/local/run.sh bash tests/local/each.sh       each suite, going on after a failure
#   tests/local/run.sh tests/test-notes.sh [ARGUMENT ...]      one of the scripts
#
# Without real root (rootless Podman) two checks fail, as the score of the out-of-memory
# killer cannot be lowered: "gets the desktop's score back" in test-system.sh and
# test_a_guard_started_from_an_app_becomes_part_of_the_desktop in tests/shell.
#
# The image (kite-tests, about 900 MB) is made at the first run, and anew when the list
# of packages in the workflow changes. `docker rmi kite-tests` takes it away.
set -euo pipefail
cd "$(dirname "$0")/../.."
engine=$(command -v docker || command -v podman) || { echo "no docker or podman" >&2; exit 1; }
packages=$(sed -n '/name: Install test tools/,/uses: actions\/checkout/p' .github/workflows/build-iso.yml |
           sed '1,/--no-install-recommends/{s/.*--no-install-recommends//;t;d};/uses:/d' | tr -d '\\\n')
tag=kite-tests:$(printf '%s' "$packages" | sha256sum | cut -c1-12)
if ! "$engine" image inspect "$tag" >/dev/null 2>&1; then
    printf 'FROM debian:trixie\nRUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends %s && rm -rf /var/lib/apt/lists/*\n' "$packages" |
        "$engine" build -t "$tag" -
fi
[ $# -gt 0 ] || set -- tests/run-all.sh
git ls-files -co --exclude-standard -z | (while IFS= read -r -d '' f; do [ -e "$f" ] || [ -L "$f" ] && printf '%s\0' "$f"; done) |
    tar --null -T - -cf - |
    nice "$engine" run --rm -i --network none --name "kite-tests-$$" "$tag" bash -c '
        mkdir /work && cd /work && tar xf - && git init -q . && git config --global --add safe.directory /work &&
        git -c user.name=t -c user.email=t@localhost add -A && exec "$@" </dev/null' _ "$@"
