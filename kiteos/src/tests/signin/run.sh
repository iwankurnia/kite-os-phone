#!/bin/bash
# A hotel's network with a sign-in page, made up in a container: the real
# NetworkManager with KiteOS's settings, a cable to a second network namespace
# where dnsmasq answers every name with the hotel's own address and a small web
# server sends everybody to its page until "Accept" is pressed. Checked:
# NetworkManager says portal, the shell's part (netsignin.py, quick.Status)
# tells it once, the sign-in is noticed soon, "no internet" is told without a
# notification, and what the check costs. Nothing outside the container is touched.
#
#   tests/signin/run.sh           (docker or podman; the image is made at the first run,
#                                  `docker rmi kite-signin-test` takes it away)
set -euo pipefail
cd "$(dirname "$0")/../.."
engine=$(command -v docker || command -v podman) || { echo "no docker or podman" >&2; exit 1; }
"$engine" image inspect kite-signin-test >/dev/null 2>&1 || "$engine" build -q -t kite-signin-test tests/signin
exec "$engine" run --rm --name "kite-signin-$$" --network none --cap-add NET_ADMIN --cap-add SYS_ADMIN --cap-add NET_RAW --cap-add NET_BIND_SERVICE --security-opt apparmor=unconfined \
    --memory 700m -v "$PWD/packages/kite-shell:/shell:ro" -v "$PWD/tests/signin:/t:ro" kite-signin-test bash /t/inside.sh "$@"
