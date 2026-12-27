#!/bin/bash
# Debian 13's image, from whichever registry lets it go: both say "toomanyrequests" now and then (as in
# build.sh). Prints its name.
set -euo pipefail
for wait in 0 20 60 120; do
    sleep "$wait"
    for i in public.ecr.aws/docker/library/debian:trixie docker.io/library/debian:trixie; do
        if docker pull -q "$i" >&2; then echo "$i"; exit 0; fi
    done
done
echo "The Debian image could not be fetched" >&2
exit 1
