#!/bin/bash
# Fetch the ad-blocking lists kite-browser starts with into its package. Later
# ones the browser fetches itself from the same places (kitebrowser/filters.py,
# which also has the checks used here). The lists' makers sign nothing and
# publish no checksums (looked for on 25 December 2026): what came is written
# into lists/SHA256SUMS, so that a package can be compared with its build.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
TO=$REPO/packages/kite-browser/usr/share/kite/browser/lists
mkdir -p "$TO"
fetch() { # name address title
    curl -fsS --proto '=https' --retry 5 --retry-delay 5 --max-time 120 --max-filesize 12582912 -o "$TO/$1.txt" "$2"
    head -c 4000 "$TO/$1.txt" | grep -q '^\[Adblock' || { echo "$1: not a filter list" >&2; exit 1; }
    head -c 4000 "$TO/$1.txt" | grep -q "^! Title: *$3 *\$" || { echo "$1: another title" >&2; exit 1; }
    [ "$(grep -c '^[^![]' "$TO/$1.txt")" -gt 100 ] || { echo "$1: nearly empty" >&2; exit 1; }
}
fetch easylist https://easylist.to/easylist/easylist.txt EasyList
fetch easyprivacy https://easylist.to/easylist/easyprivacy.txt EasyPrivacy
fetch abpindo https://raw.githubusercontent.com/ABPindo/indonesianadblockrules/master/subscriptions/abpindo.txt ABPindo
(cd "$TO" && sha256sum -- *.txt | tee SHA256SUMS && grep -H '^! Version' -- *.txt)
